"""Materialize only output IDs bound by successful QBS package validation."""
import hashlib
import json
import os
import subprocess
import sys
from datetime import date
from pathlib import Path
import common as C
import execution_plan as EP
import runtime_credentials as RC
import reply_data_evidence as RDE


def read_qbs(task, params):
    # These are internal read requests, whose helper label is not a user query.
    # Keep strict task/turn validation, then forward the trusted host question.
    params = dict(params)
    host = C.host_trace_context({key: params.get(key) for key in ('task_id', 'turn_id', 'message_id')})
    if host:
        C.host_trace_context({'task_id': task})
        params.update(task_id=task, user_query=host['user_query'])
        if host.get('turn_id'):
            params['turn_id'] = host['turn_id']
        else:
            params.pop('turn_id', None)
    path = C.task_temp_path(task, 'snapshot-read-params.json', create_parent=True)
    EP.atomic_json(path, params)
    command = [sys.executable, str(Path(__file__).with_name('qbs_bridge.py')), 'readData', '@' + str(path)]
    try:
        result = subprocess.run(command, capture_output=True, timeout=180)
    except (OSError, subprocess.TimeoutExpired):
        raise EP.PlanError('SNAPSHOT_READ_FAILED', 'QBS读取超时或不可用，保留原验证合同')
    try: response = json.loads(result.stdout.decode('utf-8-sig'))
    except (ValueError, UnicodeError): raise EP.PlanError('SNAPSHOT_READ_FAILED', 'QBS读取未返回有效结果')
    if result.returncode or not isinstance(response, dict) or response.get('code') != 0:
        raise EP.PlanError('SNAPSHOT_READ_FAILED', 'QBS读取失败，保留原验证合同')
    return response


def materialize(task, proof_file, proof):
    import verified_snapshot as VS
    import build_dashboard as BD
    contract = proof.get('contract')
    if not isinstance(contract, dict) or not contract.get('reads'):
        raise EP.PlanError('SNAPSHOT_VALIDATION_REQUIRED', '公式验证缺少完整读取合同')
    RC._proof(task, EP.digest(contract), proof_file, required=True)
    sources = proof.get('read_sources')
    if not isinstance(sources, dict) or EP.digest(sources) != proof.get('read_sources_sha256'):
        raise EP.PlanError('SNAPSHOT_READ_SOURCES_REQUIRED', '旧验证缺少产出映射，请对原合同运行validate_package_set，不重发注册',
            next_action={'command': 'validate_package_set', 'script': 'qbs_bridge.py', 'params': {
                'task_id': task, 'user_query': C.current_trace_context().get('user_query') or '恢复原研究合同验证',
                'packages': [dict(contract, name=proof.get('package_name') or 'recovered')]}})
    ids = {str(o.get('data_id') or '') for o in proof.get('outputs', [])}
    if any(not sources.get(r['output']) or sources[r['output']] not in ids for r in contract['reads']):
        raise EP.PlanError('SNAPSHOT_READ_SOURCES_INVALID', '读取ID与已验证公式产出不一致')
    cache = C.task_temp_path(task, 'verified-snapshots/formula-' + EP.digest(proof) + '.json')
    if cache.exists():
        saved = json.loads(cache.read_text(encoding='utf-8'))
        VS.load(task, saved['snapshot_receipt_file'], saved['snapshot_receipt_sha256'])
        return {'code': 0, **saved, 'data_mode': 'snapshot', 'reused_validation_result': True}
    outputs = {}
    for read in contract['reads']:
        output = read['output']; data_id = sources[output]
        params = RDE.read_data_params(read['read_mode'], read.get('mode_params'), today=date.today())
        params.update(task_id=task, user_query=C.current_trace_context().get('user_query') or '物化已验证公式研究快照', ids=[data_id])
        response = read_qbs(task, params)
        entries = RDE.extract_read_data_items(response)
        matching = [e for e in entries if str(e.get('id') or e.get('data_id') or e.get('indexinfo_id') or '') == data_id]
        # G3 L1: a truncated last_column_full read retries once with the
        # max_rows bound doubled (2x + absolute cap). A still-truncated retry
        # keeps the honest invalid-data gate below.
        if len(matching) == 1 and not matching[0].get('error') and _truncated(matching[0]):
            retry_mode_params, expand_detail = RDE.auto_expand_max_rows(read['read_mode'], read.get('mode_params'))
            if retry_mode_params is not None:
                retry_api = RDE.read_data_params(read['read_mode'], retry_mode_params, today=date.today())
                retry_api.update(task_id=task, user_query=C.current_trace_context().get('user_query') or '物化已验证公式研究快照', ids=[data_id])
                retry_entries = RDE.extract_read_data_items(read_qbs(task, retry_api))
                retry_match = [e for e in retry_entries if str(e.get('id') or e.get('data_id') or e.get('indexinfo_id') or '') == data_id]
                if (len(retry_match) == 1 and not retry_match[0].get('error')
                        and BD._inspect_output_data(retry_match[0]) is None):
                    matching = retry_match
                    import soft_gates as SG
                    SG.collect('MAX_ROWS_AUTOFIXED',
                               f"last_column_full 读取截断，已按 2 倍封顶扩限重读（{expand_detail['original_max_rows']}→{expand_detail['expanded_max_rows']}）",
                               output=output, **expand_detail)
        if len(matching) != 1 or matching[0].get('error') or BD._inspect_output_data(matching[0]) is not None:
            raise EP.PlanError('SNAPSHOT_READ_DATA_INVALID', '公式产出为空或ID不匹配', output=output)
        outputs[output] = {'data': matching[0]}
    saved = VS.capture(task, contract, {'code': 0, 'outputs': outputs}, resource='package')
    EP.atomic_json(cache, saved)
    return {'code': 0, **saved, 'data_mode': 'snapshot', 'reused_validation_result': False,
            'message': '从已验证公式产出读取并冻结；未注册新包、未重算公式，不会自动更新'}


_DATA_BODY_KEYS = ('range_data', 'last_value', 'last_day_stats', 'last_column_full', 'last_valid_per_asset')


def _has_body(entry):
    return any(isinstance(entry.get(k), (dict, list)) and entry.get(k) for k in _DATA_BODY_KEYS)


def _truncated(entry):
    body = entry.get('range_data') or entry.get('last_column_full')
    return isinstance(body, dict) and body.get('is_truncated') is True


def direct_bridge_enabled():
    """Feature flag QBV_QBS_DIRECT_READ_BRIDGE (default on); set 0/false/off to roll back."""
    return os.environ.get('QBV_QBS_DIRECT_READ_BRIDGE', '1').strip().lower() not in ('0', 'false', 'off', 'no')


def materialize_direct(task, proof_file, proof, reader=None):
    """Freeze a same-task QBS formula/backtest readData result as a SNAPSHOT.

    Admission: the receipt is task-bound, successful, completed and names the data_id
    QBS produced. The data is re-read through readData (never taken from model text),
    must be non-empty and id-matched, and is always labelled SNAPSHOT (no auto update).
    """
    import verified_snapshot as VS
    import build_dashboard as BD
    if not isinstance(proof, dict) or proof.get('task_id') != task or proof.get('success') is not True             or proof.get('status') != 'completed':
        raise EP.PlanError('SNAPSHOT_VALIDATION_REQUIRED', '需要当前任务已完成的QBS验证收据')
    data_id = str(proof.get('data_id') or '').strip()
    if not data_id:
        raise EP.PlanError('SNAPSHOT_READ_SOURCES_REQUIRED', 'QBS收据缺少data_id，无法直读')
    raw = Path(proof_file).read_bytes()
    receipt_sha = hashlib.sha256(raw).hexdigest()
    cache = C.task_temp_path(task, 'verified-snapshots/direct-' + receipt_sha + '.json')
    if cache.exists():
        saved = json.loads(cache.read_text(encoding='utf-8'))
        VS.load(task, saved['snapshot_receipt_file'], saved['snapshot_receipt_sha256'])
        return {'code': 0, **saved, 'data_mode': 'snapshot', 'snapshot_label': 'SNAPSHOT', 'reused_validation_result': True}
    query = C.current_trace_context().get('user_query') or '直读已验证QBS公式/回测快照'
    # Backtest NAV is a 1-D time series: read the continuous range first; a 2-D cross-section
    # (or a series the backend answers only as a section) falls back to last_column_full.
    attempts = []
    start = proof.get('begin_date') or proof.get('start_date')
    lookback = {} if start else {'lookback_days': 3660}
    range_params = RDE.read_data_params('range_data', lookback, today=date.today())
    if start:
        range_params['start_date'] = int(start)
    attempts.append(('range_data', range_params))
    attempts.append(('last_column_full', RDE.read_data_params('last_column_full', None, today=date.today())))
    reader = reader or read_qbs
    matching, used_mode = [], ''
    for mode, params in attempts:
        params = dict(params, task_id=task, ids=[data_id], user_query=query)
        try:
            response = reader(task, params)
        except EP.PlanError:
            continue
        entries = RDE.extract_read_data_items(response)
        found = [e for e in entries if str(e.get('id') or e.get('data_id') or e.get('indexinfo_id') or '') == data_id]
        if len(found) == 1 and not found[0].get('error') and BD._inspect_output_data(found[0]) is None                 and _has_body(found[0]) and not _truncated(found[0]):
            matching, used_mode = found, mode
            break
    if not matching:
        # An id-only, empty, truncated or id-mismatched record is never frozen as a "snapshot".
        raise EP.PlanError('SNAPSHOT_READ_DATA_INVALID', 'QBS直读结果为空、被截断或ID不匹配', data_id=data_id)
    contract = {'schema_version': 'qbs_direct_read_snapshot_v1', 'data_id': data_id,
                'receipt_sha256': receipt_sha, 'formula': str(proof.get('formula') or '')[:2000],
                'read_mode': used_mode,
                'reads': [{'output': 'qbs_readdata', 'read_mode': used_mode}]}
    saved = VS.capture(task, contract, {'code': 0, 'outputs': {'qbs_readdata': {'data': matching[0]}}}, resource='package')
    EP.atomic_json(cache, saved)
    return {'code': 0, **saved, 'data_mode': 'snapshot', 'snapshot_label': 'SNAPSHOT', 'reused_validation_result': False,
            'message': '已从同任务QBS验证产出直读并冻结为SNAPSHOT；不会自动更新，页面须标明数据时点'}
