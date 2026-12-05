from __future__ import annotations

import contextlib
import io
import json
import unittest
from pathlib import Path
from typing import Any
from erc6909_replay_check import InputError, ReplayConfig, format_report, main, parse_logs_json, parse_start_state_json, replay_json
from erc6909_replay_check.constants import MAX_UINT256, TRANSFER_TOPIC0, APPROVAL_TOPIC0, OPERATOR_SET_TOPIC0, ZERO_ADDRESS
from erc6909_replay_check.models import ReplayOutcome

A, B, S, D = (f"0x{x:040x}" for x in (10, 11, 12, 13))
P = Path(__file__).resolve().parent.parent / 'samples'
def word(value: int | str) -> str: return f'{int(value, 16) if isinstance(value, str) else value:064x}'
def log(i: int, topics: list[str], data: str = '', block: int = 10) -> dict[str, Any]: return {'blockNumber': hex(block), 'logIndex': hex(i), 'topics': topics, 'data': '0x'+data}
def transfer(i: int, caller: str = A, sender: str = A, receiver: str = B, amount: int = 1) -> dict[str, Any]: return log(i, [TRANSFER_TOPIC0, '0x'+word(sender), '0x'+word(receiver), '0x'+word(7)], word(caller)+word(amount))
def approval(i: int, amount: int = 30) -> dict[str, Any]: return log(i, [APPROVAL_TOPIC0, '0x'+word(A), '0x'+word(S), '0x'+word(7)], word(amount))
def operator(i: int, value: int = 1) -> dict[str, Any]: return log(i, [OPERATOR_SET_TOPIC0, '0x'+word(A), '0x'+word(S)], word(value))
def mint() -> dict[str, Any]: return transfer(0, A, ZERO_ADDRESS, A, 100)
def run(logs: list[dict[str, Any]], config: ReplayConfig = ReplayConfig(), start: dict[str, Any] | None = None) -> ReplayOutcome: return replay_json(json.dumps(logs), config=config, start_state_json=json.dumps(start) if start is not None else None)
def report(logs: list[dict[str, Any]], config: ReplayConfig = ReplayConfig(), start: dict[str, Any] | None = None) -> str: return format_report(run(logs, config, start))
def cli(args: list[str]) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err): code = main(args)
    return code, out.getvalue(), err.getvalue()

class ReplayTests(unittest.TestCase):
    def basic(self) -> list[dict[str, Any]]: return [mint(), approval(1), transfer(2,S,A,B,20)]
    def test_scenario_a_mint_approve_and_spend(self):
        r=run(self.basic()); self.assertEqual((r.balances[(A,7)],r.balances[(B,7)],r.allowances[(A,S,7)],r.findings),(80,20,frozenset({10}),[]))
    def test_scenario_b_over_allowance_after_spend(self):
        r=run(self.basic()+[transfer(3,S,A,B,11)]); self.assertIn('over-allowance',r.findings[0]); self.assertEqual(r.balances[(A,7)],80)
    def test_scenario_c_operator_move_exceeding_allowance_no_ambiguity(self):
        for mode in ('operator','allowance','either'):
            r=run(self.basic()+[operator(3),transfer(4,S,A,B,50)],ReplayConfig(precedence=mode)); self.assertEqual((r.balances[(A,7)],r.allowances[(A,S,7)]),(30,frozenset({10})))
    def test_scenario_d_operator_move_within_allowance_all_modes(self):
        for mode,values in [('operator',{10}),('allowance',{5}),('either',{5,10})]:
            self.assertEqual(run(self.basic()+[operator(3),transfer(4,S,A,B,5)],ReplayConfig(precedence=mode)).allowances[(A,S,7)],values)
    def test_scenario_e_infinite_allowance_unchanged(self):
        for mode in ('operator','allowance','either'):
            r=run([mint(),approval(1,MAX_UINT256),transfer(2,S,A,B,20),operator(3),transfer(4,S,A,B,5)],ReplayConfig(precedence=mode)); self.assertEqual(r.allowances[(A,S,7)],{MAX_UINT256})
    def test_scenario_f_negative_balance(self):
        r=run([mint(),transfer(1,amount=101)]); self.assertIn('negative-balance',r.findings[0]); self.assertEqual(r.balances[(A,7)],100)
        r=run([transfer(0,A,ZERO_ADDRESS,A,MAX_UINT256),transfer(1,A,ZERO_ADDRESS,A,1)])
        self.assertIn('balance-overflow',r.findings[0]); self.assertEqual(r.balances[(A,7)],MAX_UINT256); self.assertEqual(r.supplies[7],MAX_UINT256)
        r=run([transfer(0,A,ZERO_ADDRESS,A,1),transfer(1,B,ZERO_ADDRESS,B,MAX_UINT256),transfer(2,A,A,B,1)])
        self.assertIn('balance-overflow',r.findings[0]); self.assertEqual((r.balances[(A,7)],r.balances[(B,7)]),(1,MAX_UINT256))
        r=run([transfer(0,A,ZERO_ADDRESS,A,MAX_UINT256),transfer(1,A,A,A,5)])
        self.assertEqual((r.findings,r.balances[(A,7)]),([],MAX_UINT256))
    def test_scenario_g_zero_receiver_burn_vs_credit(self):
        logs=[mint(),transfer(1,receiver=ZERO_ADDRESS,amount=5)]
        self.assertEqual(run(logs).supplies[7],95); r=run(logs,ReplayConfig(zero_receiver='credit')); self.assertEqual((r.supplies[7],r.balances[(ZERO_ADDRESS,7)]),(100,5))
    def test_unknown_topic0_erc20_transfer_and_empty_topics_skipped(self):
        self.assertEqual(run([log(0,['0xddf252ad']),log(1,[])]).skipped_unknown_logs,2)
    def test_empty_log_array_clean(self): self.assertEqual(report([]),'state: skipped-unknown-logs 0\n')
    def test_out_of_order_duplicate_and_backward_skipped(self):
        r=run([mint(),log(5,[]),transfer(5),log(2,[]),transfer(3),log(6,[])])
        self.assertEqual(len(r.findings),3)
        self.assertTrue(all('out-of-order' in finding for finding in r.findings))
        self.assertIn('previous (10, 5)', r.findings[2])
        self.assertEqual(r.skipped_unknown_logs,2)
        self.assertEqual(r.balances,{(A,7):100})
        self.assertEqual(r.supplies,{7:100})
        huge = '0x' + 'f' * 4000
        item = dict(log(0, []), blockNumber=huge, logIndex=huge)
        r = run([item, item]); self.assertEqual(r.skipped_unknown_logs, 1); self.assertEqual(len(r.findings), 1)
        self.assertIn('out-of-order: log position', r.findings[0])
    def test_bad_layout_wrong_topic_count_all_events(self):
        logs=[transfer(0),operator(1),approval(2)]
        for item in logs: item['topics'].pop()
        r=run(logs); self.assertEqual(len(r.findings),3); self.assertTrue(all('bad-layout' in f for f in r.findings))
    def test_bad_layout_wrong_topic_word_length(self):
        item=transfer(0); item['topics'][1]='0x00'; self.assertIn('topic[1] requires 32 bytes',run([item]).findings[0])
    def test_bad_layout_wrong_data_length_all_events(self):
        logs=[transfer(1),operator(2),approval(3)]
        for item in logs: item['data']='0x'
        r=run([mint()]+logs)
        self.assertEqual(r.findings, [
            '10:1: bad-layout: Transfer requires 64 data bytes, got 0',
            '10:2: bad-layout: OperatorSet requires 32 data bytes, got 0',
            '10:3: bad-layout: Approval requires 32 data bytes, got 0',
        ])
        self.assertEqual(r.balances,{(A,7):100})
        self.assertEqual(r.supplies,{7:100})
        self.assertFalse(r.allowances)
        self.assertFalse(r.operators)
    def test_dirty_word_address_fields_order_and_skip(self):
        logs=[transfer(0),operator(1),approval(2)]
        for item in logs:
            for i in (1,2): item['topics'][i]='0x01'+item['topics'][i][4:]
        logs[0]['data']='0x01'+logs[0]['data'][4:]
        r=run(logs); self.assertEqual([f.split(' field ')[1].split(' ')[0] for f in r.findings],['sender','receiver','caller','owner','spender','owner','spender']); self.assertFalse(r.balances)
    def test_dirty_word_operator_bool_values(self):
        r=run([operator(0,2),operator(1,1<<255)]); self.assertEqual(len(r.findings),2); self.assertFalse(r.operators)
    def test_zero_to_zero_transfer_and_zero_amount(self):
        r=run([mint(),transfer(1,A,ZERO_ADDRESS,ZERO_ADDRESS,1),transfer(2,A,ZERO_ADDRESS,ZERO_ADDRESS,0)])
        self.assertEqual(r.findings, [
            '10:1: zero-to-zero: Transfer has both sender and receiver set to zero address',
            '10:2: zero-to-zero: Transfer has both sender and receiver set to zero address',
        ])
        self.assertEqual(r.balances,{(A,7):100})
        self.assertEqual(r.supplies,{7:100})
        self.assertFalse(r.allowances)
        self.assertFalse(r.operators)
    def test_self_transfer_negative_balance_and_valid(self):
        r=run([mint(),approval(1,20),transfer(2,S,A,A,10),transfer(3,A,A,A,101)]); self.assertEqual(r.balances[(A,7)],100); self.assertEqual(r.allowances[(A,S,7)],{10}); self.assertEqual(len(r.findings),1)
    def test_combined_over_allowance_and_negative_balance(self):
        r=run([mint(),approval(1,10),transfer(2,S,A,B,101)]); self.assertIn('over-allowance',r.findings[0]); self.assertIn('negative-balance',r.findings[1]); self.assertEqual(r.allowances[(A,S,7)],{10})
    def test_zero_amount_transfer_and_zero_address_approval_operator(self):
        a=approval(1,0); a['topics'][1]='0x'+word(ZERO_ADDRESS); o=operator(2); o['topics'][1]='0x'+word(ZERO_ADDRESS)
        r=run([transfer(0,S,A,B,0),a,o,dict(o,logIndex='0x3')]); self.assertFalse(r.findings); self.assertEqual(r.allowances[(A,S,7)],{0})
        self.assertEqual(run([operator(0),transfer(1,S,A,B,0)]).allowances[(A,S,7)],{0})
    def test_burn_from_free_emits_info_and_spends_checks_allowance(self):
        logs=[mint(),transfer(1,S,A,ZERO_ADDRESS,5)]; self.assertEqual(len(run(logs).infos),1); self.assertIn('over-allowance',run(logs,ReplayConfig(burn_from='spends')).findings[0]); self.assertFalse(run([mint(),transfer(1,S,A,ZERO_ADDRESS,101)]).infos)
        r = run([mint(), operator(1), transfer(2,S,A,ZERO_ADDRESS,5)], ReplayConfig(burn_from='spends'))
        self.assertEqual((r.findings, r.infos, r.balances[(A,7)], r.supplies[7], r.operators[(A,S)]), ([], [], 95, 95, True))
    def test_either_mode_multi_branch_zero_branch_and_revocation(self):
        logs=[mint(),approval(1,10),operator(2),transfer(3,S,A,B,5),transfer(4,S,A,B,3)]
        self.assertEqual(run(logs).allowances[(A,S,7)],{2,5,7,10}); logs += [operator(5,0),transfer(6,S,A,B,7)]; self.assertEqual(run(logs).allowances[(A,S,7)],{0,3}); logs.append(approval(7,4)); self.assertEqual(run(logs).allowances[(A,S,7)],{4})
        branches=[mint(),approval(1,10),operator(2),transfer(3,S,A,B,5),transfer(4,S,A,B,8)]
        self.assertEqual(run(branches).allowances[(A,S,7)],{2,5,10}); branches += [operator(5,0),transfer(6,S,A,B,5)]
        self.assertEqual(run(branches).allowances[(A,S,7)],{0,5}); branches.append(transfer(7,S,A,B,6)); self.assertIn('over-allowance',run(branches).findings[0])
    def test_start_state_valid_formats_and_zero_entries(self):
        state={'balances':[{'account':ZERO_ADDRESS,'id':'0x7','amount':'10'},{'account':A,'id':7,'amount':0}], 'allowances':[{'owner':A,'spender':S,'id':'7','amount':0}], 'operators':[{'owner':A,'spender':S,'approved':False}]}
        for mode in ('burn','credit'):
            r=run([],ReplayConfig(zero_receiver=mode),state); self.assertEqual(r.supplies[7],10); self.assertNotIn('allowance',format_report(r))
    def test_start_state_rejects_unknown_and_wrong_keys(self):
        for state in ({'other':[]},{'balances':[{'account':A}]},{'operators':[{'owner':A,'spender':S,'approved':True,'extra':0}]}):
            with self.assertRaises(InputError): parse_start_state_json(json.dumps(state))
    def test_start_state_rejects_normalized_duplicates(self):
        for name,entry in [('balances',{'account':A,'id':7,'amount':1}),('allowances',{'owner':A,'spender':S,'id':7,'amount':1}),('operators',{'owner':A,'spender':S,'approved':True})]:
            other=dict(entry); key='account' if name=='balances' else 'owner'; other[key]=other[key].upper().replace('0X','0x');
            if 'id' in other: other['id']='0x7'
            with self.assertRaises(InputError): parse_start_state_json(json.dumps({name:[entry,other]}))
    def test_start_state_rejects_bad_addresses_uints_and_bools(self):
        for value in (True,1.0,-1,MAX_UINT256+1,'0x'+'1'*65,'9'*79,'1\n','01'):
            with self.assertRaises(InputError): parse_start_state_json(json.dumps({'balances':[{'account':A,'id':value,'amount':1}]}))
        for addr in ('0x1','0x'+'g'*40,A+'\n'):
            with self.assertRaises(InputError): parse_start_state_json(json.dumps({'balances':[{'account':addr,'id':1,'amount':1}]}))
        with self.assertRaises(InputError): parse_start_state_json(json.dumps({'operators':[{'owner':A,'spender':S,'approved':1}]}))
    def test_log_parser_rejects_non_array_and_non_object(self):
        for value in ({},[1]):
            with self.assertRaises(InputError): parse_logs_json(json.dumps(value))
    def test_log_parser_rejects_missing_required_fields(self):
        for key in ('blockNumber','logIndex','topics','data'):
            item=transfer(0); del item[key]
            with self.assertRaises(InputError): parse_logs_json(json.dumps([item]))
    def test_log_parser_rejects_malformed_hex_and_trailing_newline(self):
        for key,value in [('blockNumber','0x'),('logIndex','0x'),('data','0x0'),('data','0xgg'),('topics',['0xgg'])]+[(key, ['0x00\n'] if key=='topics' else '0x00\n') for key in ('blockNumber','logIndex','topics','data')]:
            item=transfer(0); item[key]=value
            with self.assertRaises(InputError): parse_logs_json(json.dumps([item]))
    def test_log_parser_rejects_removed_true_and_non_bool(self):
        for value in (True,1,'false'):
            item=dict(transfer(0),removed=value)
            with self.assertRaises(InputError): parse_logs_json(json.dumps([item]))
        self.assertEqual(len(parse_logs_json(json.dumps([dict(transfer(0),removed=False,extra='anything')]))),1)

    def test_log_parser_validates_and_requires_single_contract_address(self):
        c1, c2 = f"0x{1:040x}", f"0x{2:040x}"
        same = [dict(mint(), address=c1), dict(approval(1), address=c1.upper().replace("0X", "0x"))]
        parsed = parse_logs_json(json.dumps(same))
        self.assertEqual([item.address for item in parsed], [c1, c1])
        with self.assertRaises(InputError):
            parse_logs_json(json.dumps([dict(mint(), address="not-an-address")]))
        mixed_contracts = [dict(mint(), address=c1), dict(approval(1), address=c1), dict(transfer(2, S, A, B, 20), address=c2)]
        with self.assertRaises(InputError):
            parse_logs_json(json.dumps(mixed_contracts))
        with self.assertRaises(InputError):
            parse_logs_json(json.dumps([dict(mint(), address=c1), approval(1)]))
        with self.assertRaises(InputError):
            parse_logs_json(json.dumps([mint(), dict(approval(1), address=c1)]))

    def test_either_mode_bounds_allowance_branching(self):
        total = 1 << 30
        logs = [transfer(0, A, ZERO_ADDRESS, A, total), approval(1, total), operator(2, 1)]
        for i in range(30):
            logs.append(transfer(3 + i, S, A, B, 1 << i))
        r = run(logs)
        self.assertEqual(len(r.findings), 1)
        self.assertIn("allowance-branch-limit", r.findings[0])
        self.assertEqual(r.balances[(A, 7)], 1)
        self.assertEqual(r.balances[(B, 7)], total - 1)
        self.assertNotIn((A, S, 7), r.allowances)
        self.assertIn((A, S, 7), r.unknown_allowances)
        self.assertIn(f"state: unknown-allowance owner={A} spender={S} id=7", format_report(r))
        revoked = run(logs + [operator(33, 0), transfer(34, S, A, B, 1)])
        self.assertTrue(any("allowance-unknown" in f for f in revoked.findings))
        self.assertEqual(revoked.balances[(A, 7)], 1)
        reset = run(logs + [operator(33, 0), approval(34, 5), transfer(35, S, A, B, 1)])
        self.assertNotIn((A, S, 7), reset.unknown_allowances)
        self.assertEqual(reset.allowances[(A, S, 7)], frozenset({4}))
        self.assertEqual(reset.balances[(A, 7)], 0)
        for mode in ("operator", "allowance"):
            clean = run(logs, ReplayConfig(precedence=mode))
            self.assertEqual(clean.findings, [])
            self.assertEqual(clean.balances[(A, 7)], 1)
    def test_strict_json_rejects_duplicate_keys_and_nonstandard_constants(self):
        for parser in (parse_logs_json,parse_start_state_json):
            for text in ('{"x":1,"x":2}','NaN','Infinity','-Infinity'):
                with self.assertRaises(InputError): parser(text)
        with self.assertRaises(InputError):
            parse_logs_json('[{"blockNumber":"0x1","blockNumber":"0x2","logIndex":"0x0","topics":[],"data":"0x"}]')
        with self.assertRaises(InputError):
            parse_start_state_json('{"balances":[],"balances":[]}')
        with self.assertRaises(InputError):
            parse_start_state_json('{"balances":[{"account":"' + A + '","id":1,"id":2,"amount":1}]}')
        huge = '9' * 5000
        logs = '[{"blockNumber":"0x1","logIndex":"0x0","topics":[],"data":"0x","extra":' + huge + '}]'
        self.assertEqual(replay_json(logs).skipped_unknown_logs, 1)
        state = '{"balances":[{"account":"' + A + '","id":' + huge + ',"amount":1}]}'
        with self.assertRaises(InputError): parse_start_state_json(state)
    def test_cli_missing_required_logs_arg_exits_2(self): self.assertEqual(cli([])[0],2)
    def test_cli_missing_option_values_and_bad_choices_exit_2(self):
        for opt in ('--start-state','--precedence','--zero-receiver','--burn-from'): self.assertEqual(cli([opt])[0],2)
        for opt in ('--precedence','--zero-receiver','--burn-from'): self.assertEqual(cli([opt,'bad','x'])[0],2)
    def test_cli_unreadable_logs_or_start_state_file_exits_2(self):
        for args in ([str(P/'nonexistent')],[str(P)],['--start-state',str(P/'nonexistent'),str(P/'clean_basic.json')],['--start-state',str(P),str(P/'clean_basic.json')]):
            code,out,err=cli(args); self.assertEqual((code,out),(2,'')); self.assertTrue(err.startswith('error: '))
    def test_cli_exit_0_clean_and_start_state_samples(self):
        for args,expected in [([str(P/'clean_basic.json')],'clean_basic'),(['--start-state',str(P/'start_state.json'),str(P/'window_logs.json')],'window_logs')]: self.assertEqual(cli(args),(0,(P/(expected+'.expected.txt')).read_text(),''))
    def test_cli_exit_1_violations_and_burn_from_spends_samples(self):
        for args,expected in [([str(P/'violations.json')],'violations'),(['--burn-from','spends',str(P/'burn_from.json')],'burn_from_spends')]: self.assertEqual(cli(args),(1,(P/(expected+'.expected.txt')).read_text(),''))
    def test_cli_exit_2_removed_log_sample(self): self.assertEqual(cli([str(P/'removed_log.json')]),(2,'',(P/'removed_log.stderr.expected.txt').read_text()))

if __name__ == '__main__': unittest.main()
