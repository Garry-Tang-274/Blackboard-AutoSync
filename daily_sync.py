"""Handle a daily catch-up or an interval trigger and review the local study queue."""
from datetime import datetime, timedelta
import argparse
import json
import os
import subprocess
import sys
import uuid
import bb_sync as bb
from study_window import CHINA


def is_due(now, state):
    if state.get('handled_date') == now.date().isoformat():
        return state.get('handled_schedule_time', '20:00') != '20:00' and now.hour >= 20
    if now.hour >= 20:
        return True
    yesterday = (now.date() - timedelta(days=1)).isoformat()
    return bool(state.get('installed_date')) and state['installed_date'] <= yesterday and state.get('handled_date', '') < yesterday


def sync_once(root, log, *, headed=False):
    run_id = uuid.uuid4().hex
    command = [sys.executable, str(root / 'bb_sync.py'), 'sync', '--run-id', run_id]
    if headed:
        command.append('--headed')
    try:
        with log.open('a', encoding='utf-8') as output:
            result = subprocess.run(command, cwd=root, env=dict(os.environ, PYTHONUTF8='1'),
                                    stdout=output, stderr=subprocess.STDOUT)
        path = root / 'reports/latest.json'
        report = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    except (OSError, ValueError) as exc:
        return dict(status='failed', message='无法启动同步或读取最终报告：' + bb.error_label(exc))
    status = report.get('status')
    if (report.get('run_id') != run_id or not report.get('finished_at')
            or status not in ('synced', 'partial', 'failed', 'interrupted', 'paused', 'auth_required')
            or (status == 'synced' and report.get('complete') is not True)
            or result.returncode != bb.exit_code(status)):
        return dict(status='failed', message='本轮没有匹配的最终报告，请检查同步日志。')
    if status in ('synced', 'partial') and not report.get('counts', {}).get('pages'):
        report.update(status='failed', complete=False, message='未读取任何课程页面，请检查网络和访问权限。')
    return report


def review_queue(root, on, *, scan=False):
    # No queue baseline means a download-only installation, not an error.
    if not (root / '.state/study-handoff/state.json').is_file():
        return dict(queue_initialized=False)
    from study_queue import StudyQueue
    with bb.single_instance(root):
        queue = StudyQueue(root)
        stats = {}
        if scan:
            delta = queue.scan()
            stats.update(added=delta['added'], pending_count=len(delta['pending']))
        review = queue.review(on)
    missing = sum(item['needs_source_review'] for item in review['class_coverage'])
    return dict(queue_initialized=True, ready_handoff_count=len(review['ready']),
                unmapped_handoff_count=len(review['needs_mapping']), missing_class_count=missing,
                pending_handoff=bool(review['ready'] or review['needs_mapping'] or missing),
                handoff_review_path=str(queue.directory / ('review-' + on.isoformat() + '.json')),
                **stats)


def run(root, dry_run=False, *, interval=False):
    state_path = root / ('.state/scheduled-sync.json' if interval else '.state/study-handoff/daily-sync.json')
    state = json.loads(state_path.read_text(encoding='utf-8')) if state_path.exists() else {}
    now = datetime.now(CHINA)
    if interval:
        # Windows determines the cadence. Coalesce a timer and a logon in the
        # same clock hour, without delaying the next scheduled slot after logon.
        hour = now.replace(minute=0, second=0, microsecond=0).isoformat()
        checkpoint = dict(handled_hour=hour)
        due = state.get('handled_hour') != hour
        reason = '本小时的间隔任务已处理'
    else:
        if not state.get('installed_date'):
            state['installed_date'] = now.date().isoformat()
        checkpoint = dict(handled_date=now.date().isoformat(), handled_schedule_time='20:00')
        due = is_due(now, state)
        reason = '今天已处理或尚未到 20:00 且没有错过的运行'
    if dry_run:
        return dict(due=due, local_date=now.date().isoformat(), action='read-only check')
    if not due:
        # Early downloads may have entered the timetable window since the last scan.
        retry_scan = state.get('queue_scan_pending', False)
        review = review_queue(root, now.date(), scan=retry_scan)
        if retry_scan:
            state.update(review)
            state.pop('queue_scan_pending')
            bb.write_json(state_path, state)
        return dict(due=False, reason=reason, **review)
    logs = root / '.state/logs'
    logs.mkdir(parents=True, exist_ok=True)
    log = logs / (('sync-' if interval else 'daily-sync-') + now.strftime('%Y%m%d-%H%M%S') + '.log')
    # Keep the scheduling checkpoint, not yesterday's counters or report identity.
    state = {k: state[k] for k in ('installed_date', 'queue_scan_pending', *checkpoint) if k in state}
    state.update(started_at=bb.now(), status='running', log_path=str(log))
    bb.write_json(state_path, state)
    report = sync_once(root, log)
    if (not interval and report['status'] == 'failed' and not report.get('counts', {}).get('pages')
            and any('ERR_CONNECTION_CLOSED' in i.get('message', '') for i in report.get('issues', []))
            and not bb.Config.load(root / 'config.json').sync_headed):
        state['retry_of'] = report['run_id']
        report = sync_once(root, log, headed=True)
    status = report['status']
    state.update(status=status, finished_at=bb.now(), run_id=report.get('run_id'), counts=report.get('counts', {}),
                 pages=report.get('counts', {}).get('pages', 0),
                 complete=status == 'synced' and report.get('complete') is True)
    if report.get('message'):
        state['message'] = report['message']
    if status in ('synced', 'partial', 'paused', 'auth_required'):
        state.update(checkpoint)
    # Another local job can take the lock between download and queue review.
    # In that case retry only the scan, not the already successful download.
    if status in ('synced', 'partial') and (root / '.state/study-handoff/state.json').is_file():
        state['queue_scan_pending'] = True
    bb.write_json(state_path, state)
    state.update(review_queue(root, datetime.now(CHINA).date(), scan=state.get('queue_scan_pending', False)))
    state.pop('queue_scan_pending', None)
    bb.write_json(state_path, state)
    return state


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--interval', action='store_true',
                        help='Handle a Windows interval/logon trigger instead of the 20:00 catch-up.')
    args = parser.parse_args(argv)
    try:
        if args.dry_run:
            result = run(bb.ROOT, True, interval=args.interval)
        else:
            with bb.single_instance(bb.ROOT / '.state/daily-controller'):
                result = run(bb.ROOT, interval=args.interval)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return bb.exit_code(result['status']) if 'status' in result else 0
    except (RuntimeError, OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
