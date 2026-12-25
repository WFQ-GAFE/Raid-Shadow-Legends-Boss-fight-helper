import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import controller_manager as manager_module
from lifecycle_observability import ObservedIpc


class FakeIpc:
    def __init__(self):
        self.value = {'sequence': 3, 'agentInstanceId': 77, 'screen': 'result', 'events': [
            {'sequence': 1, 'reason': 'battle_finished_observed'},
            {'sequence': 2, 'reason': 'result_screen_observed'},
            {'sequence': 3, 'reason': 'result_dialog_disabled'}]}
        self.ledger = {}
    def lifecycle(self): return self.value
    def battle_ledger(self): return self.ledger


def test_short_lived_transitions_are_recovered_once_without_changing_state():
    base = FakeIpc()
    output = []
    ipc = ObservedIpc(base, lambda **row: output.append(row['lifecycle']))
    assert ipc.lifecycle() is base.value
    count = len(output)
    ipc.lifecycle()
    assert len(output) == count
    assert [r['observation']['reason'] for r in output if r['event'] == 'native_transition'] == [
        'battle_finished_observed', 'result_screen_observed', 'result_dialog_disabled']


def test_ring_overflow_is_explicit_and_agent_reload_resets_cursor():
    base = FakeIpc(); output = []
    ipc = ObservedIpc(base, lambda **r: output.append(r['lifecycle']))
    ipc.lifecycle()
    base.value = {'sequence': 40, 'agentInstanceId': 77, 'events': [{'sequence': 40, 'reason': 'later'}]}
    ipc.lifecycle()
    gaps = [r for r in output if r['event'] == 'native_history_gap']
    assert gaps[-1]['fromSequence'] == 4 and gaps[-1]['toSequence'] == 39
    base.value = {'sequence': 1, 'agentInstanceId': 88, 'events': [{'sequence': 1, 'reason': 'reloaded'}]}
    ipc.lifecycle()
    assert any(r.get('observation', {}).get('reason') == 'reloaded' for r in output)


def test_terminal_snapshot_preserves_effects_and_availability_without_addresses():
    base = FakeIpc(); output = []
    base.ledger = {'terminalState': {'battleGeneration': 2, 'observedAtTick': 100,
        'actorsAvailable': True, 'bossesAvailable': False,
        'pointers': {'context': 999999}, 'battle': {'finished': True, 'turn': 410},
        'heroes': [{'id': 4, 'dead': True, 'healthPct': 0, 'effects': [{'effectTypeId': 470, 'turnsLeft': 2}]}]}}
    ipc = ObservedIpc(base, lambda **r: output.append(r['lifecycle']))
    ipc.lifecycle()
    row = next(r for r in output if r['event'] == 'terminal_battle_observed')
    assert row['availability']['bossesAvailable'] is False
    assert row['context']['entities'][0]['effects'][0]['effectTypeId'] == 470
    assert row['context']['battle']['finished'] is True
    assert '999999' not in json.dumps(output)


def test_console_and_critical_history_survive_ui_clear_and_decision_rotation():
    with TemporaryDirectory() as directory, patch.object(manager_module, 'PROJECT_ROOT', Path(directory)):
        manager = manager_module.ControllerManager()
        manager.journal.max_bytes = 600
        manager.journal.keep_files = 2
        manager.append('奇美拉结算目标未全部达成：未完成试炼 8000621；正在执行第 3 次免费重整。')
        manager.append('@@raid-telemetry ' + json.dumps({'lifecycle': {'event': 'result_objectives_unmet', 'missingTrialIds': [8000621]}}))
        for i in range(30):
            manager.append('@@raid-telemetry ' + json.dumps({'decision': {'number': i, 'data': 'x' * 100}}))
        manager.clear_logs('chimera')
        assert manager.snapshot()['logs'] == []
        records = [json.loads(line) for line in manager.critical_journal.path.read_text(encoding='utf-8').splitlines()]
        assert any(r['event'] == 'console' and '8000621' in r['message'] for r in records)
        assert any(r.get('lifecycle', {}).get('event') == 'result_objectives_unmet' for r in records)
        assert not any(r['event'] == 'decision' for r in records)


def test_console_redacts_binding_and_guard_dump():
    sanitize = manager_module.diagnostic_console_text
    assert 'secret-name' not in sanitize('已绑定游戏内账户 secret-name（玩家 ID 12345）')
    assert '777777' not in sanitize('未执行；校验详情：context=777777')
    assert 'private-token' not in sanitize("失败 token='private-token', context=999999")


def test_preparation_details_and_ignored_result_survive_observation():
    base = FakeIpc()
    base.value.update(screen='team_selection', selection={
        'valid': True, 'filled': True, 'bossMode': 'chimera', 'heroTypeIds': [1,2,3,4,5],
        'context': 987654321, 'autoBattle': False, 'quickBattle': False})
    base.value['events'] = [{'sequence': 3, 'reason': 'stale_result_dialog_ignored',
        'screen': 'team_selection', 'uiEpoch': 5, 'resultGenerationRetired': True}]
    output = []
    ObservedIpc(base, lambda **row: output.append(row['lifecycle'])).lifecycle()
    event = next(row for row in output if row['event'] == 'native_transition')
    assert event['observation']['resultGenerationRetired'] is True
    state = next(row for row in output if row['event'] == 'lifecycle_observed')
    assert state['selection']['valid'] and state['selection']['heroTypeIds'] == [1,2,3,4,5]
    assert '987654321' not in json.dumps(output)


def test_command_answers_and_the_agent_diagnostic_are_logged_once():
    base = FakeIpc()
    base.answer = {'type': 'lifecycle_ack', 'sessionId': 5, 'nonce': 9, 'action': 2, 'status': 'rejected',
                   'reason': 'battle_context_changed', 'observedAtTick': 100, 'extra': 'dropped'}
    base.line = 'lifecycle_free_regroup_ready_check response=0 command=0 in_progress=1'
    base.acknowledgement = lambda: base.answer
    base.diagnostic = lambda: base.line
    output = []
    ipc = ObservedIpc(base, lambda **row: output.append(row['lifecycle']))
    assert ipc.acknowledgement() is base.answer and ipc.acknowledgement() is base.answer
    assert output == [
        {'event': 'command_ack', 'acknowledgement': {key: value for key, value in base.answer.items() if key != 'extra'}},
        {'event': 'agent_diagnostic', 'message': base.line}]
    # A skill command the agent accepted is already in the log as the command itself.
    base.answer = {'type': 'command_ack', 'sessionId': 5, 'nonce': 10, 'status': 'submitted', 'observedAtTick': 101}
    ipc.acknowledgement()
    assert len(output) == 2
    base.answer = {'type': 'command_ack', 'sessionId': 5, 'nonce': 11, 'status': 'rejected', 'reason': 'stale',
                   'observedAtTick': 102}
    ipc.acknowledgement()
    assert output[-1]['event'] == 'command_ack' and output[-1]['acknowledgement']['reason'] == 'stale'
    # The diagnostic line is logged again only when it changed; a screen change reads it too.
    base.line = 'takeover_interrupted reason=game_pause_clicked source=mouse'
    ipc.lifecycle()
    assert [row['message'] for row in output if row['event'] == 'agent_diagnostic'] == [
        'lifecycle_free_regroup_ready_check response=0 command=0 in_progress=1', base.line]
    ipc.note_diagnostic()
    assert sum(row['event'] == 'agent_diagnostic' for row in output) == 2


def test_the_diagnostics_bundle_holds_the_newest_logs_and_the_facts():
    import io
    import os
    import zipfile

    import diagnostics_bundle

    with TemporaryDirectory() as folder:
        root = Path(folder)
        (root / 'logs' / 'critical').mkdir(parents=True)
        for index in range(4):
            path = root / 'logs' / f'decisions-{index}.jsonl'
            path.write_text(f'{{"n":{index}}}\n', encoding='utf-8')
            os.utime(path, (1000 + index, 1000 + index))
        (root / 'logs' / 'critical' / 'decisions-9.jsonl').write_text('{}\n', encoding='utf-8')
        (root / 'logs' / 'desktop-lifecycle.log').write_text('started\n', encoding='utf-8')
        forecast = root / 'cache' / 'hydra-forecast' / 'abc-1'
        forecast.mkdir(parents=True)
        (forecast / 'verdict.json').write_text('{"status":"applied"}', encoding='utf-8')
        (forecast / 'forecast.json').write_text('{"big":true}', encoding='utf-8')
        name, data = diagnostics_bundle.build(root, {'version': '1.1.7', 'agentBuildId': 7})
        assert name.startswith('RSL-Boss-helper-diagnostics-') and name.endswith('.zip')
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            names = set(archive.namelist())
            facts = json.loads(archive.read('facts.json'))
        assert names == {'logs/decisions-3.jsonl', 'logs/decisions-2.jsonl', 'logs/critical/decisions-9.jsonl',
                         'logs/desktop-lifecycle.log', 'hydra-forecast/abc-1/verdict.json', 'facts.json'}
        assert facts['version'] == '1.1.7' and facts['agentBuildId'] == 7
        assert {row['name'] for row in facts['files']} == names - {'facts.json'}
