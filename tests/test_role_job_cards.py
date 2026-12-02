"""Job cards stay loadable, self-contained, and keep the confirmed reporting policy."""
import json
import re
import pathlib
import shutil
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
ROLES = ('front', 'planner', 'dev', 'qa')
DISPATCH_ELEMENTS = ('模型供应商', '具体模型', '思考强度')
# ASCII 字母边界：紧挨中文也能命中，又不误伤 precursor 一类英文词。
VENDOR_NAMES = re.compile(
    r'(?<![A-Za-z])(?:claude|anthropic|antigravity|codex|cursor|gemini|grok|openai|chatgpt|gpt'
    r'|opus|sonnet|haiku|fable|deepseek|glm)(?![A-Za-z])',
    re.IGNORECASE,
)
# 规则包入口列举仓库级文件时的 CLAUDE 指 CLAUDE.md 这个文件，不是厂商绑定。
REPO_FILE_LIST = 'AGENTS、CLAUDE、NOTICE'

ELEMENT_KEYS = ('provider', 'model', 'reasoning_effort')
REPORT_KEYS = (*ELEMENT_KEYS, 'effort_passing', 'dispatched', 'actual_model', 'actual_reasoning_effort')
PASSED = '已实际传参'
RECORD_ONLY = '仅记录（宿主不支持传参）'
NO_OPTION = '不支持（无该选项）'
UNSPECIFIABLE = '宿主不支持指定'
OBSERVED_ONLY = '只记实际值'
FALSE_DECLARATION = '不得把未指定的值写成已指定'
UNVERIFIED = '未验证'
VERIFIED = '已核实实际生效'
BLOCKED = 'blocked'
INPUT_SOURCES = ('调用输入记录', 'START 记录')
SNAPSHOT = '创建响应快照'
TURN_EVENT = '本轮运行事件'
CUMULATIVE = '尝试次数与预算沿用累计，不清零'
DEVIATION_BLOCKS = '读回的当前登记配置偏离派单：记 `blocked`'
UNVERIFIED_PASSES = '「未验证」不等于「不符」，本身不阻断'
NO_REUSE = '续接、补派和返修重派各留本次调用的证据，不沿用别次的'
CONFLICT_REJECTS = '几种记录对同一次调用说法不一致的，不算已传参'


def read(path):
    return (ROOT / path).read_text(encoding='utf-8')


def rt_section(name):
    """按标题取 RT.md 的一节（到下一个一级或二级标题为止）；找不到就报错。"""
    lines = read('rules/RT.md').splitlines()
    starts = [i for i, line in enumerate(lines)
              if line == f'## {name}' or line.startswith(f'## {name}：')]
    if len(starts) != 1:
        raise AssertionError(f'RT.md 里「{name}」节数量为 {len(starts)}')
    body = [lines[starts[0]]]
    for line in lines[starts[0] + 1:]:
        if line.startswith(('# ', '## ')):
            break
        body.append(line)
    return '\n'.join(body)


def front_required_sections():
    """从前台岗位文件解析必读的 RT 节名。"""
    listing = read('rules/roles/front/role.md').split('## 前台必读的 RT 各节', 1)
    if len(listing) != 2:
        return []
    return re.findall(r'^- 「([^」]+)」', listing[1].split('\n## ', 1)[0], re.MULTILINE)


def front_corpus():
    """前台按岗位说明能读到的全部文字：岗位三份文件、规则包入口「日常使用」节和必读的 RT 节。"""
    own = [read(f'rules/roles/front/{part}.md') for part in ('role', 'norms', 'handbook')]
    return '\n'.join([*own, daily_use_section(), *map(rt_section, front_required_sections())])


def daily_use_section():
    return between(read('rules/README.md'), '## 日常使用', '## 已有工单')


def installed_files():
    """约定安装集：rules/ 全部文件、CONSTITUTION.md、VERSION。"""
    pack = [path.relative_to(ROOT).as_posix() for path in (ROOT / 'rules').rglob('*') if path.is_file()]
    return sorted([*pack, 'CONSTITUTION.md', 'VERSION'])


def outside_names():
    """仓库根上不随包安装的文件，按文件名和去掉后缀的名字匹配。"""
    names = set()
    for path in ROOT.iterdir():
        if path.is_file() and not path.name.startswith('.') and path.name not in installed_files():
            names.update({path.name, path.stem})
    return names


def startup_lines(path, text):
    """岗位文件逐行都算开工引用；其他文件只取讲阅读的行。"""
    lines = text.splitlines()
    if path.endswith('/role.md'):
        return lines
    return [line for line in lines if re.search('开工时读|开工时与|必读|要读|先读|通读|阅读', line)]


def outside_references(path, text, installed_root):
    """返回开工引用里指向安装集以外的文件；installed_root 是只含安装集的目录。"""
    found = []
    basenames = {pathlib.PurePosixPath(item).name for item in installed_files()}
    for line in startup_lines(path, text):
        for target in re.findall(r'\]\(([^)#]+)(?:#[^)]*)?\)', line):
            resolved = (installed_root / path).parent / target
            if not (resolved.is_file() and resolved.resolve().is_relative_to(installed_root.resolve())):
                found.append(target)
        prose = re.sub(r'\]\([^)]*\)', ']', line)
        for name in re.findall(r'[A-Za-z][A-Za-z0-9_-]*\.md', prose):
            if name not in basenames:
                found.append(name)
        for name in sorted(outside_names()):
            if '.' not in name and re.search(rf'(?<![A-Za-z0-9_-]){re.escape(name)}(?![A-Za-z0-9_.-])', prose):
                found.append(name)
    return found


def between(text, start, end):
    return text.split(start, 1)[1].split(end, 1)[0]


# 下面三个函数是测试侧对 RT.md 条文的判定写法，用来跑合成样例的正反例；
# 规则包本身没有运行时代码，它们通过不代表任何宿主会强制执行这些规则。
def dispatch_gaps(record, host_supports_effort, sent_effort, unaccepted=(), specified=None):
    """缺项判定：sent_effort 是实际调用带出的思考强度，没带为 None。

    unaccepted 是宿主不接受指定的供应商/模型项；specified 是调用实际指定的值，None 表示不核对。
    """
    gaps = [key for key in ELEMENT_KEYS if not record.get(key)]
    for key in ('provider', 'model'):
        value = record.get(key)
        if value == UNSPECIFIABLE:
            if key not in unaccepted:
                gaps.append(f'false_{key}')
        elif value and (key in unaccepted or (specified is not None and specified.get(key) != value)):
            gaps.append(f'claimed_{key}')
    effort, passing = record.get('reasoning_effort'), record.get('effort_passing')
    if effort == NO_OPTION:
        if passing != NO_OPTION:
            gaps.append('effort_passing')
    elif effort == UNSPECIFIABLE:
        if host_supports_effort:
            gaps.append('false_reasoning_effort')
        if passing not in (RECORD_ONLY, NO_OPTION):
            gaps.append('effort_passing')
    elif passing not in (PASSED, RECORD_ONLY):
        gaps.append('effort_passing')
    else:
        if effort and passing == RECORD_ONLY:
            # 仅记录的档位单独占着字段，等于这一项没有二选一声明。
            gaps.append('reasoning_effort')
        if host_supports_effort and (passing != PASSED or sent_effort != effort):
            gaps.append('not_passed')
        elif not host_supports_effort and passing == PASSED:
            gaps.append('effort_passing')
    return gaps


def sent_effort(evidence, call):
    """只认绑定到本次调用、能表明显式传参的证据；说法不一致或没有证据都返回 None。

    响应快照只有标明排除了继承与默认值（excludes_inheritance）时才算证据。
    """
    values = {item['effort'] for item in evidence
              if item['call'] == call
              and (item['source'] in INPUT_SOURCES
                   or (item['source'] == SNAPSHOT and item.get('excludes_inheritance')))}
    return values.pop() if len(values) == 1 else None


def input_effort(call_input):
    """调用输入里显式写出的思考强度；没写为 None，不看响应与继承。"""
    options = call_input.get('target', {}).get('options', [])
    return next((item['value'] for item in options if item['id'] == 'effort'), None)


def dedup_key_ok(key, previous_key, same_request):
    """同一次请求重试复用旧键，新 attempt 必须换键。"""
    return (key == previous_key) == same_request


def actual_value(value, source):
    return value if value and source == TURN_EVENT else UNVERIFIED


def reconciliation_gates(text):
    """从条文里解析重派前要逐项确认的门槛，判定随文档走，不在测试里另抄一份。"""
    listed = between(text, '重新派之前先对账旧运行', '任一项')
    parts = (part.strip().removeprefix('逐项确认').removeprefix('确认') for part in re.split('[：，、；]', listed))
    return [part for part in parts if part]


def may_redispatch(gates, state):
    """条文列出的门槛逐项为 True 才可重派；不明（None 或缺项）按未决。"""
    return all(state.get(gate) is True for gate in gates)


def attempt_count_ok(text, used, claimed):
    """条文写明累计不清零时，重派后的次数必须是已用次数加一；没写则条文拦不住重新计数。"""
    return CUMULATIVE not in text or claimed == used + 1


def dispatch_status(text, actual, config_deviates):
    """按条文判派后状态；条文没写到的情形返回 None。"""
    if config_deviates and DEVIATION_BLOCKS in text:
        return BLOCKED
    if not config_deviates and actual == UNVERIFIED and UNVERIFIED_PASSES in text:
        return UNVERIFIED
    return None


def passing_claim_ok(text, records, call, declared):
    """能否认定本次调用已传 declared；条文没写的限制视为拦不住。"""
    usable = [item for item in records if item['call'] == call or NO_REUSE not in text]
    values = {item['effort'] for item in usable}
    if CONFLICT_REJECTS not in text:
        return declared in values
    return values == {declared}


def may_attempt(text, used):
    """已尝试 used 次后能否再派；条文没写上限视为拦不住。"""
    cap = re.search(r'同一任务、角色、阶段的尝试至多 (\d+) 次', text)
    return cap is None or used < int(cap.group(1))


def deployment_calls():
    """DEPLOYMENT.md 里的三段派单调用示例。"""
    section = read('DEPLOYMENT.md').split('#### T3 场景派单示例', 1)[1]
    return [json.loads(block) for block in re.findall(r'```json\n(.*?)\n```', section, re.DOTALL)]


def call_target(call):
    """调用输入里显式写出的提供方、模型与选项；不看正文、响应或继承。"""
    target = call.get('target', {})
    options = call.get('modelOptions') or target.get('options') or []
    return (call.get('provider') or target.get('providerInstanceId'),
            call.get('model') or target.get('model'),
            {item['id']: item['value'] for item in options})


def seat_claims(call):
    """调用正文里逐席位的派单记录。"""
    claims = []
    for line in (call.get('prompt') or call['task']).split('\n'):
        if 'provider=' not in line:
            continue
        head, body = line.rstrip('。').split('：', 1)
        record = dict(part.split('=', 1) for part in body.split('；'))
        record['seat'] = head
        claims.append(record)
    return claims


def backed_by(record, call):
    effort = re.fullmatch(r'(.+)（参数 (.+)）', record['reasoning_effort'])
    provider, model, options = call_target(call)
    return (effort is not None and (provider, model) == (record['provider'], record['model'])
            and options.get(effort[2]) == effort[1])


def unbacked_seats(call, calls):
    """声称已实际传参、但既不能由本次调用输入作证、也没引用到自己那次调用的席位。"""
    missing = []
    for record in seat_claims(call):
        claim = record.get('effort_passing', '')
        if not claim.startswith(PASSED):
            continue
        cited = re.search(r'传参证据：.*?「([^」]+)」.*调用输入记录', claim)
        if cited:
            sources = [item for item in calls if item['title'] == cited[1]]
            backed = len(sources) == 1 and backed_by(record, sources[0])
        else:
            backed = backed_by(record, call)
        if not backed:
            missing.append(record['seat'])
    return missing


SEAT_NAMES = ('规划', '开发', '独立验收')


def rt_sample_claims(text):
    """RT.md 代码块样例里每一处「已实际传参」，返回 (席位, 引用的调用编号或 None)。

    文本样例在本行引用；JSON 样例字段不承载证据，引用写在紧随代码块的说明段里。
    简报字段的取值枚举（用 | 分隔）不是声称。
    """
    claims = []
    blocks = list(re.finditer(r'^[ \t]*```(\w*)\n(.*?)\n[ \t]*```[ \t]*$', text, re.MULTILINE | re.DOTALL))
    for block in blocks:
        language, body = block[1], block[2]
        after = text[block.end():].lstrip('\n').split('\n\n', 1)[0]
        if language == 'text':
            for line in body.splitlines():
                if f'effort_passing={PASSED}' in line:
                    cited = re.search(r'调用输入记录 `?(call-[a-z0-9-]+)', line)
                    claims.append((line.split('席位', 1)[0], cited and cited[1]))
            continue
        if language != 'json' or PASSED not in body or f'{PASSED} |' in body:
            continue
        data = json.loads(body.strip())
        if 'planner_dispatch' in data:
            records = [('规划', data['planner_dispatch'])]
        else:
            records = [(seat['seat'], seat) for seat in data['seats']]
        for name, record in records:
            if record['effort_passing'] == PASSED:
                cited = re.search(name + r'席位引用调用输入记录 `(call-[a-z0-9-]+)`', after)
                claims.append((name, cited and cited[1]))
    return claims


def claims_backed(claims):
    """逐席位有引用；同一席位引用一致，不同席位不能共用一次调用。"""
    if not claims or any(call is None for _, call in claims):
        return False
    by_seat = {}
    for seat, call in claims:
        by_seat.setdefault(seat, set()).add(call)
    calls = [next(iter(value)) for value in by_seat.values()]
    return all(len(value) == 1 for value in by_seat.values()) and len(set(calls)) == len(calls)


def report_gaps(seat):
    return [key for key in REPORT_KEYS if seat.get(key) in (None, '')]


def verification(requested, actual):
    if actual == UNVERIFIED:
        return UNVERIFIED
    if requested == UNSPECIFIABLE:
        # 没有派单值可比：只记实际值，既不算已核实生效，也不算不符。
        return OBSERVED_ONLY
    return VERIFIED if actual == requested else BLOCKED


def seat_line(line):
    record = dict(part.split('=', 1) for part in line.split('：', 1)[1].split('；') if '=' in part)
    if 'effort_passing' in record:
        # 传参证据引用附在状态后面，判传参状态时去掉；引用本身由样例证据测试单独核对。
        record['effort_passing'] = re.sub(r'（传参证据：[^）]*）$', '', record['effort_passing'])
    return record


def rt_examples():
    return between(read('rules/RT.md'), '**派单三要素示例（合成，厂商中立）**', '**回执**')


def rt_dispatch_records():
    records = [seat_line(line) for line in rt_examples().splitlines()
               if '席位：provider=' in line]
    records.append(json.loads(between(rt_examples(), '```json\n', '\n```'))['planner_dispatch'])
    return records


def rt_receipt_example():
    section = between(read('rules/RT.md'), '回执另带 `seats`', '## 显式 RT')
    return json.loads(between(section, '```json\n', '\n'  '   ```').strip())


class RoleJobCardsTests(unittest.TestCase):
    def test_job_cards_exist(self):
        for role in ROLES:
            for part in ('role', 'norms', 'handbook'):
                self.assertTrue((ROOT / f'rules/roles/{role}/{part}.md').is_file(), f'{role}/{part}')

    def test_front_card_records_translation_and_on_demand_reporting(self):
        for path in ('rules/roles/front/norms.md',):
            with self.subTest(path=path):
                text = (ROOT / path).read_text(encoding='utf-8')
                self.assertIn('对人说人话', text)
                self.assertIn('有结果或需要用户决定时再报', text)
                self.assertIn('派发不等于完成', text)
                self.assertNotIn('拟每 15 分钟简报一次', text)
                self.assertNotIn('每 15 分钟简报一次', text)

    def test_front_card_drops_periodic_briefing(self):
        text = (ROOT / 'rules/roles/front/norms.md').read_text(encoding='utf-8')
        self.assertIn('有结果或需要用户决定时再报', text)
        self.assertIn('不采用固定间隔简报', text)
        self.assertNotIn('拟每 15 分钟简报一次', text)

    def test_loading_is_described_as_session_start_not_hook(self):
        for path in ('rules/README.md',):
            with self.subTest(path=path):
                text = (ROOT / path).read_text(encoding='utf-8')
                self.assertIn('会话开始时', text)
                self.assertIn('不是 hook 自动注入', text)

    def test_rules_pack_has_no_outbound_markdown_links(self):
        pack = (ROOT / 'rules').resolve()
        for path in pack.rglob('*.md'):
            text = path.read_text(encoding='utf-8')
            for link in re.findall(r'\[[^\]]+\]\(([^)]+)\)', text):
                target = link.split('#', 1)[0]
                if not target:
                    continue
                resolved = (path.parent / target).resolve()
                self.assertTrue(
                    resolved.is_relative_to(pack) and resolved.is_file(),
                    f'{path.relative_to(ROOT)} -> {link}',
                )
                self.assertNotIn('/docs/', resolved.as_posix())

    def test_dispatch_documents_name_all_three_elements(self):
        for path in (
            'rules/RT.md',
            'rules/README.md',
            'rules/roles/front/role.md',
            'rules/roles/front/norms.md',
            'rules/roles/planner/norms.md',
            'rules/roles/qa/norms.md',
            'rules/roles/dev/norms.md',
        ):
            with self.subTest(path=path):
                self.assertTrue(
                    any(all(term in line for term in DISPATCH_ELEMENTS) for line in read(path).splitlines()),
                    '没有任何一行同时写明模型供应商、具体模型、思考强度',
                )

    def test_missing_dispatch_elements_are_gated(self):
        expected = {
            'front': ('完整性清单不过', '任何一项不过，前台不交', '不支持（无该选项）', '仅记录（宿主不支持传参）'),
            'rules/roles/planner/norms.md': ('退回前台', '不得派发', '不支持（无该选项）', '仅记录（宿主不支持传参）'),
            'rules/roles/qa/norms.md': ('必查项', '`blocked`', '打回规划补齐'),
            'rules/roles/dev/norms.md': ('`blocked`', '交回规划补齐', '不凭猜测开工'),
        }
        for path, phrases in expected.items():
            text = front_corpus() if path == 'front' else read(path)
            for phrase in phrases:
                with self.subTest(path=path, phrase=phrase):
                    self.assertIn(phrase, text)

        clause = between(read('rules/RT.md'), '**派单三要素（必写）。**', '## 冻结与调用记录')
        for phrase in (
            *DISPATCH_ELEMENTS, '第二评审', '不支持（无该选项）', '仅记录（宿主不支持传参）', '缺项判定',
            '退回前台补齐', '不接单', '不得派发', '开发预检阻断项', '必查项', '`blocked`', '打回规划补齐',
        ):
            with self.subTest(path='rules/RT.md', phrase=phrase):
                self.assertIn(phrase, clause)

    def test_brief_requires_planner_dispatch(self):
        section = between(read('rules/RT.md'), '## 简报：前台交给规划的格式', '## 操作顺序')
        brief = json.loads(between(section, '```json\n', '\n```'))
        self.assertEqual(set(brief['planner_dispatch']), {'provider', 'model', 'reasoning_effort', 'effort_passing'})
        item = next(line for line in section.splitlines() if line.startswith('8. '))
        self.assertIn('planner_dispatch', item)
        for term in DISPATCH_ELEMENTS:
            self.assertIn(term, item)

    def test_synthetic_dispatch_examples_cover_each_handoff(self):
        examples = between(read('rules/RT.md'), '**派单三要素示例（合成，厂商中立）**', '**回执**')
        for phrase in (
            '前台 → 规划', '规划 → 开发', '规划 → 独立验收', '"planner_dispatch"',
            '开发席位：provider=', '独立验收席位：provider=', 'reasoning_effort=不支持（无该选项）',
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, examples)

    def test_front_boundary_allows_recording_planner_dispatch(self):
        text = read('rules/roles/front/role.md')
        self.assertNotIn('不选队形或模型', text)
        self.assertIn('不替规划选开发或验收的模型与思考强度', text)

    def test_rules_pack_is_vendor_neutral(self):
        for sample in ('用Claude做', 'gpt-6.2-sol', '交给SONNET'):
            self.assertIsNotNone(VENDOR_NAMES.search(sample), sample)
        self.assertIsNone(VENDOR_NAMES.search('precursor'))
        for path in sorted((ROOT / 'rules').rglob('*.md')):
            with self.subTest(path=path.relative_to(ROOT).as_posix()):
                text = path.read_text(encoding='utf-8').replace(REPO_FILE_LIST, '')
                self.assertEqual(VENDOR_NAMES.findall(text), [])


class DispatchVerificationAndReportTests(unittest.TestCase):
    def assert_phrases(self, path, text, phrases):
        for phrase in phrases:
            with self.subTest(path=path, phrase=phrase):
                self.assertIn(phrase, text)

    def test_rules_require_effort_passing_mark(self):
        clause = between(read('rules/RT.md'), '**派单三要素（必写）。**', '## 冻结与调用记录')
        self.assert_phrases('rules/RT.md', clause, (
            '支持传参而不传的，算缺项', '**传参留痕（必写）。**', '`effort_passing`', PASSED, RECORD_ONLY,
            '思考强度没写传参状态', '写了档位但调用没带参数', '不按事后读回的当前配置',
        ))
        self.assert_phrases('front', front_corpus(), ('`effort_passing`', PASSED, RECORD_ONLY, '算缺项'))
        for path in ('planner', 'dev', 'qa'):
            self.assert_phrases(path, read(f'rules/roles/{path}/norms.md'),
                                ('`effort_passing`', PASSED, RECORD_ONLY, '算缺项'))

    def test_old_record_only_wording_is_gone(self):
        for path in [*sorted((ROOT / 'rules').rglob('*.md')), ROOT / 'DEPLOYMENT.md']:
            with self.subTest(path=path.relative_to(ROOT).as_posix()):
                self.assertNotIn('仅记录、宿主不支持传参', path.read_text(encoding='utf-8'))

    def test_synthetic_dispatch_records_have_no_gaps(self):
        records = rt_dispatch_records()
        self.assertEqual(len(records), 5)
        for record in records:
            with self.subTest(record=record):
                effort = record['reasoning_effort']
                sent = None if effort in (NO_OPTION, UNSPECIFIABLE) else effort
                unaccepted = tuple(key for key in ('provider', 'model') if record[key] == UNSPECIFIABLE)
                self.assertEqual(dispatch_gaps(record, sent is not None, sent, unaccepted), [])
        record_only = {**records[0], 'reasoning_effort': UNSPECIFIABLE, 'effort_passing': RECORD_ONLY}
        self.assertEqual(dispatch_gaps(record_only, False, None), [])

    def test_negative_dispatch_missing_elements(self):
        record = rt_dispatch_records()[0]
        for key in (*ELEMENT_KEYS, 'effort_passing'):
            with self.subTest(missing=key):
                broken = {k: v for k, v in record.items() if k != key}
                self.assertIn(key, dispatch_gaps(broken, True, record['reasoning_effort']))

    def test_negative_effort_written_but_not_passed(self):
        record = rt_dispatch_records()[0]
        self.assertEqual(record['effort_passing'], PASSED)
        cases = {
            '调用没带参数': (record, True, None),
            '带的值与记录不一致': (record, True, 'another-level'),
            '支持传参却标仅记录': ({**record, 'effort_passing': RECORD_ONLY}, True, None),
            '不支持传参却标已传参': (record, False, None),
        }
        for name, args in cases.items():
            with self.subTest(case=name):
                self.assertTrue(dispatch_gaps(*args))

    def test_rules_bind_passing_evidence_to_the_call(self):
        clause = between(read('rules/RT.md'), '**传参证据（绑定该次调用）。**', '**缺项判定。**')
        self.assert_phrases('rules/RT.md', clause, (
            '绑定到该次派单调用本身', '显式出现在调用输入中', 'START 记录', '可被补设或清除，不是传参证据',
            '读回有值不能补认当次已传参', '读回缺项也不能单凭它判当次未传参', '不得写「已实际传参」',
        ))
        self.assertNotIn('按读回值核对', read('rules/RT.md'))
        self.assertNotIn('用于核对传参留痕', read('rules/RT.md'))
        self.assertNotIn('按缺项或不符处理', read('DEPLOYMENT.md'))
        self.assert_phrases('front', front_corpus(), ('传参证据', '当前', 'START 记录'))
        for path in ('planner', 'dev', 'qa'):
            self.assert_phrases(path, read(f'rules/roles/{path}/norms.md'),
                                ('传参证据', '当前', 'START 记录'))

    def test_negative_config_set_or_cleared_later_is_not_evidence(self):
        record = rt_dispatch_records()[0]
        effort = record['reasoning_effort']

        def item(source, value, call='attempt-1'):
            return {'source': source, 'effort': value, 'call': call}

        def gaps(*evidence):
            return dispatch_gaps(record, True, sent_effort(evidence, 'attempt-1'))

        self.assertEqual(gaps(item('调用输入记录', effort)), [])
        # 已传后清除：当前配置缺项推翻不了当次证据。
        self.assertEqual(gaps(item('START 记录', effort), item('当前配置', None)), [])
        cases = {
            '漏传后补设': (item('调用输入记录', None), item('当前配置', effort)),
            '只有事后读回的当前配置': (item('当前配置', effort),),
            '沿用别次调用的证据': (item('调用输入记录', effort, 'attempt-0'),),
            '两种调用记录说法不一致': (item('START 记录', effort), item('调用输入记录', None)),
        }
        for name, evidence in cases.items():
            with self.subTest(case=name):
                self.assertEqual(gaps(*evidence), ['not_passed'])

    def test_negative_inherited_effort_in_response_is_not_passing(self):
        record = rt_dispatch_records()[0]
        effort = record['reasoning_effort']
        # delegate_task 没带 target.options，同模型继承上游配置，响应仍带 high。
        call_input = {'target': {'providerInstanceId': 'provider-a', 'model': 'model-coding'}}
        response = {'options': [{'id': 'effort', 'value': effort}]}
        inherited = response['options'][0]['value']
        self.assertEqual(inherited, effort)
        self.assertIsNone(input_effort(call_input))

        def item(source, value, **extra):
            return {'source': source, 'effort': value, 'call': 'attempt-1', **extra}

        def gaps(*evidence):
            return dispatch_gaps(record, True, sent_effort(evidence, 'attempt-1'))

        self.assertEqual(gaps(item(SNAPSHOT, inherited)), ['not_passed'])
        self.assertEqual(gaps(item('调用输入记录', input_effort(call_input)), item(SNAPSHOT, inherited)),
                         ['not_passed'])
        explicit = {'target': {**call_input['target'], 'options': [{'id': 'effort', 'value': effort}]}}
        self.assertEqual(gaps(item('调用输入记录', input_effort(explicit))), [])
        self.assertEqual(gaps(item(SNAPSHOT, effort, excludes_inheritance=True)), [])

        # 判定器只在测试里，同一反例必须同时由规则条文兜住。
        clause = between(read('rules/RT.md'), '**传参证据（绑定该次调用）。**', '**缺项判定。**')
        self.assert_phrases('rules/RT.md', clause, (
            '同次响应不等于显式传参', '能排除继承与默认值', '仅凭响应里带值不得认定已传参',
        ))
        self.assert_phrases('rules/RT.md', read('rules/RT.md'), ('即使继承或默认值让响应带出同一档位',))
        self.assert_phrases('front', front_corpus(),
                            ('显式出现在调用输入中', '继承与默认值', '仅凭响应里带值不得认定已传参'))
        for path in ('planner', 'dev', 'qa'):
            self.assert_phrases(path, read(f'rules/roles/{path}/norms.md'),
                                ('显式出现在调用输入中', '继承与默认值', '仅凭', '响应里带值不算'))
        section = between(read('DEPLOYMENT.md'), '#### 继承与默认值', '#### 重派与去重键')
        self.assert_phrases('DEPLOYMENT.md', section, (
            'delegate_task', 't3_thread_launch', 'create_threads', '未新建线程或子任务', '记「未验证」',
        ))
        for tool in ('`delegate_task`', '内置 `create_threads`', '`t3_thread_launch`'):
            with self.subTest(tool=tool):
                row = next(line for line in section.splitlines() if line.startswith(f'| {tool} |'))
                self.assertTrue(row.endswith('| 未验证 |'), row)

    def test_negative_new_attempt_must_not_reuse_dedup_key(self):
        self.assertTrue(dedup_key_ok('key-a1', 'key-a1', same_request=True))
        self.assertTrue(dedup_key_ok('key-a2', 'key-a1', same_request=False))
        self.assertFalse(dedup_key_ok('key-a1', 'key-a1', same_request=False))
        self.assertFalse(dedup_key_ok('key-a2', 'key-a1', same_request=True))

        rules = read('rules/RT.md')
        self.assertNotIn('沿用原有的去重键', rules)
        recovery = between(rules, '## 失败、恢复与完成', '## 续办与交接')
        for path, text in (('rules/RT.md', recovery), ('front', front_corpus())):
            self.assert_phrases(path, text, ('旧键只用于旧调用对账', '新 attempt', '新', '同一次请求重试', '复用该次的键'))
        redispatch = between(rules, '**派后核实（必做）。**', '**向用户回报三要素（必写）。**')
        self.assert_phrases('rules/RT.md', redispatch, ('新 attempt，用新的去重键', '旧键只用于旧调用对账'))
        section = between(read('DEPLOYMENT.md'), '#### 重派与去重键', '#### 不支持时的写法')
        self.assert_phrases('DEPLOYMENT.md', section, (
            'clientRequestId', '`commandId` 与 `threadId` 仍相同', '获准的新 attempt 用新的', '本次未实测',
        ))

    def test_actual_value_must_trace_to_the_turn(self):
        self.assertEqual(actual_value('model-coding', TURN_EVENT), 'model-coding')
        for source in ('线程级设置', '请求值', '来源无法区分'):
            with self.subTest(source=source):
                self.assertEqual(actual_value('model-coding', source), UNVERIFIED)
        clause = between(read('rules/RT.md'), '**派后核实（必做）。**', '**向用户回报三要素（必写）。**')
        self.assert_phrases('rules/RT.md', clause, ('能追溯到本次运行事件', '线程级或会话级设置', '字段有值不等于实测'))
        self.assert_phrases('front', front_corpus(), ('能追溯到本次运行事件', '字段有值不等于实测'))
        for path in ('planner', 'dev', 'qa'):
            self.assert_phrases(path, read(f'rules/roles/{path}/norms.md'),
                                ('能追溯到本轮运行事件', '分不清来源'))
        deployment = read('DEPLOYMENT.md')
        self.assert_phrases('DEPLOYMENT.md', deployment, (
            '**实际模型（`actual_model`）**：一律记「未验证」', 'thread/settings/updated', '非空不足以证明',
        ))
        self.assertNotIn('非空时记实测值', deployment)

    def test_redispatch_requires_reconciling_the_old_run(self):
        clause = between(read('rules/RT.md'), '**派后核实（必做）。**', '**向用户回报三要素（必写）。**')
        for path, text in (('rules/RT.md', clause), ('front', front_corpus())):
            self.assert_phrases(path, text, (
                '重新派之前先对账旧运行', '旧 run 已停', '写入', '停线', '权限与授权没有变化', '不重派',
            ))
            self.assertLess(text.index('重新派之前先对账旧运行'), text.index('按三要素重新派规划'))

    def test_negative_unknown_side_effects_block_redispatch(self):
        expected = ('旧 run 已停', '写入已核对', '停线保持', '权限与授权没有变化', '外部副作用已查清')
        cleared = dict.fromkeys(expected, True)
        sources = {
            'rules/RT.md': between(read('rules/RT.md'), '**派后核实（必做）。**', '**向用户回报三要素（必写）。**'),
            # 前台只从必读的 RT 节读到这道门槛，不再另抄一份。
            'front': front_corpus(),
        }
        for path, text in sources.items():
            gates = reconciliation_gates(text)
            with self.subTest(path=path, case='旧 run 已停且写入已核对，外部副作用不明'):
                self.assertFalse(may_redispatch(gates, {**cleared, '外部副作用已查清': None}))
            for gate in expected:
                for unclear in (False, None):
                    with self.subTest(path=path, gate=gate, state=unclear):
                        self.assertFalse(may_redispatch(gates, {**cleared, gate: unclear}))
            with self.subTest(path=path, case='全部清楚'):
                self.assertTrue(may_redispatch(gates, cleared))
            with self.subTest(path=path, case='清单'):
                self.assertEqual(gates, list(expected))
        self.assertIn('拆卡与派单', front_required_sections())

    def test_negative_redispatch_must_not_reset_attempt_count(self):
        sources = {
            'rules/RT.md': between(read('rules/RT.md'), '**派后核实（必做）。**', '**向用户回报三要素（必写）。**'),
            'front': front_corpus(),
        }
        for path, text in sources.items():
            for used, reset in ((1, 1), (2, 1), (2, 0)):
                with self.subTest(path=path, used=used, claimed=reset):
                    self.assertFalse(attempt_count_ok(text, used, reset))
            with self.subTest(path=path, case='累计加一'):
                self.assertTrue(attempt_count_ok(text, 1, 2))
            with self.subTest(path=path, case='条文'):
                self.assertIn(f'对账通过后才按三要素重新派规划；{CUMULATIVE}；', text)

    def front_dispatch_rules(self):
        return {
            'rules/RT.md': read('rules/RT.md'),
            # 前台从必读的 RT 节读到这些规则。
            'front': front_corpus(),
        }

    def test_negative_deviating_config_must_block(self):
        for path, text in self.front_dispatch_rules().items():
            with self.subTest(path=path):
                self.assertEqual(dispatch_status(text, UNVERIFIED, config_deviates=True), BLOCKED)
                self.assert_phrases(path, text, ('当前配置偏离只触发对账，不改写该次调用的传参结论',))

    def test_negative_unverified_alone_must_not_block(self):
        for path, text in self.front_dispatch_rules().items():
            with self.subTest(path=path):
                status = dispatch_status(text, UNVERIFIED, config_deviates=False)
                self.assertEqual(status, UNVERIFIED)
                self.assertNotIn(status, (BLOCKED, VERIFIED))
                self.assert_phrases(path, text, ('但不得写成已核实，任务明确要求实测时不得宣称满足',))

    def test_negative_conflicting_or_reused_evidence_is_not_passing(self):
        def item(source, effort, call='attempt-2'):
            return {'source': source, 'effort': effort, 'call': call}

        cases = {
            '两种记录说法不一致': [item('START 记录', 'high'), item('调用输入记录', None)],
            '沿用别次调用的证据': [item('调用输入记录', 'high', 'attempt-1')],
        }
        for path, text in self.front_dispatch_rules().items():
            for name, records in cases.items():
                with self.subTest(path=path, case=name):
                    self.assertFalse(passing_claim_ok(text, records, 'attempt-2', 'high'))
            with self.subTest(path=path, case='本次记录一致'):
                records = [item('START 记录', 'high'), item('调用输入记录', 'high')]
                self.assertTrue(passing_claim_ok(text, records, 'attempt-2', 'high'))

    def test_negative_fourth_attempt_must_be_rejected(self):
        for path, text in self.front_dispatch_rules().items():
            for used in (3, 4):
                with self.subTest(path=path, used=used):
                    self.assertFalse(may_attempt(text, used))
            with self.subTest(path=path, case='未到上限'):
                self.assertTrue(may_attempt(text, 2))
            self.assert_phrases(path, text, ('换会话、改候选或换前台都不清零', '达到任一上限即停止'))

    def test_rules_require_post_dispatch_verification(self):
        clause = between(read('rules/RT.md'), '**派后核实（必做）。**', '**向用户回报三要素（必写）。**')
        self.assert_phrases('rules/RT.md', clause, (
            '派发回执', '`actual_model`', '`actual_reasoning_effort`', '观测不到的记「未验证」',
            '不得把派单值冒充实测值', '记 `blocked`，停线打回规划', '不编造核实步骤', '也不是实际生效值',
        ))
        self.assert_phrases('front', front_corpus(), ('实际', UNVERIFIED, '派单值', '记 `blocked`'))
        for path in ('planner', 'dev', 'qa'):
            self.assert_phrases(path, read(f'rules/roles/{path}/norms.md'),
                                ('实际', UNVERIFIED, '派单值', '记 `blocked`'))

    def test_unverified_is_never_reported_as_verified(self):
        seat = rt_receipt_example()['seats'][0]
        self.assertEqual(verification(seat['model'], seat['actual_model']), VERIFIED)
        self.assertEqual(seat['actual_reasoning_effort'], UNVERIFIED)
        self.assertEqual(verification(seat['reasoning_effort'], seat['actual_reasoning_effort']), UNVERIFIED)
        self.assertEqual(verification(seat['model'], 'another-model'), BLOCKED)
        report = next(line for line in rt_examples().splitlines() if line.startswith('开发席位：已派发'))
        self.assertIn(f'（{VERIFIED}）', report)
        self.assertIn('reasoning_effort=派单值 high，实际未验证', report)

    def test_rules_require_reporting_three_elements_to_user(self):
        clause = between(read('rules/RT.md'), '**向用户回报三要素（必写）。**', '身份与授权来自用户')
        shared = ('派发后、进展中、完成播报', UNVERIFIED, NO_OPTION, '已派发', VERIFIED)
        self.assert_phrases('rules/RT.md', clause, (*DISPATCH_ELEMENTS, *shared))
        self.assert_phrases('front', front_corpus(), (*DISPATCH_ELEMENTS, *shared))
        self.assert_phrases('rules/roles/planner/norms.md', read('rules/roles/planner/norms.md'),
                            ('`seats`', '核实状态', '已派发不等于已核实实际生效'))
        completion = between(read('rules/RT.md'), '## 完成步骤', '## 项目导航与接手')
        self.assert_phrases('rules/RT.md', completion, (*DISPATCH_ELEMENTS, '核实状态'))

    def test_planner_receipt_carries_report_fields(self):
        section = between(read('rules/RT.md'), '回执另带 `seats`', '## 显式 RT')
        self.assert_phrases('rules/RT.md', section, [f'`{key}`' for key in REPORT_KEYS])
        for seat in rt_receipt_example()['seats']:
            self.assertEqual(report_gaps(seat), [])

    def test_negative_report_missing_model_or_effort(self):
        seat = rt_receipt_example()['seats'][0]
        for key in ('model', 'reasoning_effort', 'actual_model', 'actual_reasoning_effort'):
            for broken in ({k: v for k, v in seat.items() if k != key}, {**seat, key: ''}):
                with self.subTest(missing=key, seat=broken):
                    self.assertEqual(report_gaps(broken), [key])

    def test_deployment_records_observability_findings(self):
        section = between(read('DEPLOYMENT.md'), '#### 派后核实：T3 实际可观测性', '#### 不支持时的写法')
        self.assert_phrases('DEPLOYMENT.md', section, (
            'create_thread', 'read_thread', 'executedModel', 't3_thread_configure', '宿主登记值',
            '一律记「未验证」', '本次未实测',
        ))

    def test_version_and_changelog(self):
        self.assertEqual(read('VERSION').strip(), '0.10.0')
        changelog = read('CHANGELOG.md')
        self.assertEqual(between(changelog, '## Unreleased', '## 0.10.0 (stable)').strip(), '')
        self.assertIn('2026-12-01', between(changelog, '## 0.10.0 (stable)', '## 0.9.0 (stable)'))
        self.assertIn('2026-11-29', between(changelog, '## 0.9.0 (stable)', '## 0.8.0 (stable)'))
        self.assertTrue(read('CONSTITUTION.md').startswith('# 通用AI开发宪法 v0.4.0\n'))


class DeclareNotSpecifyTests(unittest.TestCase):
    """三要素必须声明，不必指定。判定器只在测试里，每个反例同时要求条文兜住。"""

    DECLARED = {'provider': UNSPECIFIABLE, 'model': UNSPECIFIABLE,
                'reasoning_effort': UNSPECIFIABLE, 'effort_passing': RECORD_ONLY}
    BOTH = ('provider', 'model')

    def clause(self, start, end):
        return between(read('rules/RT.md'), start, end)

    def assert_phrases(self, text, phrases):
        for phrase in phrases:
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, text)

    def test_declaring_host_cannot_specify_is_qualified(self):
        for passing in (RECORD_ONLY, NO_OPTION):
            with self.subTest(passing=passing):
                record = {**self.DECLARED, 'effort_passing': passing}
                self.assertEqual(dispatch_gaps(record, False, None, self.BOTH), [])
        # 逐项判断：只有思考强度不能指定时，供应商和模型照常指定。
        mixed = {**self.DECLARED, 'provider': 'provider-a', 'model': 'model-coding'}
        specified = {'provider': 'provider-a', 'model': 'model-coding'}
        self.assertEqual(dispatch_gaps(mixed, False, None, specified=specified), [])
        self.assert_phrases(self.clause('**派单三要素（必写）。**', '**缺项判定。**'), (
            '必须声明，不必指定', f'该项写「{UNSPECIFIABLE}」', '三项逐项判断', FALSE_DECLARATION,
            f'思考强度声明「{UNSPECIFIABLE}」时', '不得写「已实际传参」',
        ))
        example = next(record for record in rt_dispatch_records() if record['provider'] == UNSPECIFIABLE)
        self.assertEqual({key: example[key] for key in self.DECLARED}, self.DECLARED)

    def test_negative_unspecified_written_as_specified(self):
        record = rt_dispatch_records()[0]
        effort = record['reasoning_effort']
        specified = {key: record[key] for key in self.BOTH}
        self.assertEqual(dispatch_gaps(record, True, effort, specified=specified), [])
        self.assertEqual(dispatch_gaps(record, True, effort, self.BOTH), ['claimed_provider', 'claimed_model'])
        self.assertEqual(dispatch_gaps(record, True, effort, specified={}),
                         ['claimed_provider', 'claimed_model'])
        self.assertEqual(dispatch_gaps(record, False, None), ['effort_passing'])
        self.assertEqual(dispatch_gaps(record, True, None), ['not_passed'])
        self.assertEqual(dispatch_gaps({**self.DECLARED, 'effort_passing': PASSED}, False, None, self.BOTH),
                         ['effort_passing'])
        self.assert_phrases(self.clause('**缺项判定。**', '- 前台 → 规划缺项'), (
            '声明与实际不符', '没指定却写成已指定',
        ))

    def test_negative_declaring_unsupported_when_host_accepts(self):
        self.assertEqual(
            dispatch_gaps(self.DECLARED, True, None),
            ['false_provider', 'false_model', 'false_reasoning_effort'],
        )
        self.assert_phrases(self.clause('**派单三要素（必写）。**', '**传参留痕（必写）。**'), (
            '宿主接受指定的项照常指定，不得用这个声明代替', '支持传参而不传的，算缺项',
        ))
        self.assert_phrases(self.clause('**缺项判定。**', '- 前台 → 规划缺项'),
                            (f'宿主接受指定却写「{UNSPECIFIABLE}」',))

    def test_negative_missing_declaration(self):
        for key in ELEMENT_KEYS:
            for broken in ({k: v for k, v in self.DECLARED.items() if k != key}, {**self.DECLARED, key: ''}):
                with self.subTest(missing=key, record=broken):
                    self.assertIn(key, dispatch_gaps(broken, False, None, self.BOTH))
        clause = self.clause('**缺项判定。**', '**派后核实（必做）。**')
        self.assert_phrases(clause, (
            '缺项指缺声明', f'既没有指定值、又没有「{UNSPECIFIABLE}」', '三要素缺任一声明',
            '不因某项没有指定而算缺项', '退回前台补齐', '不得派发', '开发预检阻断项',
        ))

    def test_negative_expected_level_alone_in_the_field(self):
        base = rt_dispatch_records()[0]
        alone = {**base, 'effort_passing': RECORD_ONLY}
        self.assertEqual(dispatch_gaps(alone, False, None), ['reasoning_effort'])
        # 旁边带了附加记录也救不回来：字段里仍然没有声明。
        self.assertEqual(dispatch_gaps({**alone, '沿用默认': 'high'}, False, None), ['reasoning_effort'])
        self.assertIn('reasoning_effort', dispatch_gaps(alone, True, None))
        declared = {**alone, 'reasoning_effort': UNSPECIFIABLE, '沿用默认': '未核实', '期望档位': 'high'}
        self.assertEqual(dispatch_gaps(declared, False, None), [])

        self.assert_phrases(self.clause('**派单三要素（必写）。**', '**传参留痕（必写）。**'), (
            '字段本身只有二选一声明', '期望或默认档位只可作附加记录', '不得单独占据字段',
        ))
        self.assert_phrases(self.clause('**缺项判定。**', '- 前台 → 规划缺项'),
                            ('期望或默认档位单独占据 `reasoning_effort` 字段',))
        sample = next(line for line in rt_examples().splitlines() if line.startswith('宿主不支持逐线程传参时'))
        written = dict(part.split('=', 1) for part in sample.split('`')[1].split('；') if '=' in part)
        self.assertEqual(written, {'reasoning_effort': UNSPECIFIABLE, 'effort_passing': RECORD_ONLY})
        self.assertIn('沿用默认：', sample)

    def test_negative_no_document_leaves_a_level_alone_in_the_field(self):
        alone = re.compile(rf'reasoning_effort=(?!{UNSPECIFIABLE})[^；`\n]+；effort_passing={re.escape(RECORD_ONLY)}')
        self.assertIsNotNone(alone.search(f'reasoning_effort=high；effort_passing={RECORD_ONLY}'))
        for path in [*sorted((ROOT / 'rules').rglob('*.md')), ROOT / 'DEPLOYMENT.md']:
            with self.subTest(path=path.relative_to(ROOT).as_posix()):
                self.assertIsNone(alone.search(path.read_text(encoding='utf-8')))

    def test_dev_and_qa_checks_follow_the_declaration(self):
        for role in ('dev', 'qa'):
            text = read(f'rules/roles/{role}/norms.md')
            with self.subTest(role=role):
                self.assert_phrases(text, (
                    f'指定值或「{UNSPECIFIABLE}」，两者都是合法声明', '缺任一声明', '声明与实际不符',
                    '期望或默认档位单独占据字段', '不因与声明不同而阻断', '原文为准',
                ))
                self.assertNotIn('缺任一项', text)

    def test_every_read_back_block_carries_the_exception(self):
        # 规范里复述了「不符即阻断」的行，同一行必须带上未指定项的例外。
        for role in ('planner', 'dev', 'qa'):
            lines = [line for line in read(f'rules/roles/{role}/norms.md').splitlines()
                     if '记 `blocked`' in line and ('派单不符' in line or '任务卡不符' in line or '偏离派单' in line)]
            with self.subTest(role=role):
                self.assertTrue(lines)
                for line in lines:
                    self.assertIn('不因与声明不同而阻断', line)

    def test_unspecified_items_are_never_reported_as_verified(self):
        self.assertEqual(verification(UNSPECIFIABLE, UNVERIFIED), UNVERIFIED)
        self.assertEqual(verification(UNSPECIFIABLE, 'model-coding'), OBSERVED_ONLY)
        self.assert_phrases(self.clause('**派后核实（必做）。**', '**向用户回报三要素（必写）。**'), (
            f'声明「{UNSPECIFIABLE}」的项没有派单值', '实际值记「未验证」', '不因与该声明不同而算下文的「不符」',
            '能追溯到本次运行事件', '宪法 C2',
        ))
        self.assert_phrases(self.clause('**向用户回报三要素（必写）。**', '身份与授权来自用户'), (
            f'「已指定」还是「{UNSPECIFIABLE}」', '「已核实实际生效」还是「未验证」', '不写成已指定',
        ))

    def test_brief_and_receipt_accept_the_declaration(self):
        section = between(read('rules/RT.md'), '## 简报：前台交给规划的格式', '## 操作顺序')
        planner = json.loads(between(section, '```json\n', '\n```'))['planner_dispatch']
        for key in ELEMENT_KEYS:
            with self.subTest(field=key):
                self.assertIn(UNSPECIFIABLE, planner[key])
        item = next(line for line in section.splitlines() if line.startswith('8. '))
        self.assert_phrases(item, (f'指定值或「{UNSPECIFIABLE}」', '缺声明'))
        self.assert_phrases(section, ('缺声明或声明与实际不符）时，调研单同样不交、不接',))
        receipt = between(read('rules/RT.md'), '回执另带 `seats`', '## 显式 RT')
        self.assert_phrases(receipt, (f'`reasoning_effort` 写指定值或「{UNSPECIFIABLE}」', UNVERIFIED))
        seat = {**rt_receipt_example()['seats'][0], **self.DECLARED}
        self.assertEqual(report_gaps(seat), [])

    def test_synced_documents_use_the_declaration(self):
        front = read('rules/roles/front/norms.md')
        self.assert_phrases(front, ('必须声明，不必指定', UNSPECIFIABLE, '缺声明的简报不交'))
        planner = read('rules/roles/planner/norms.md')
        self.assert_phrases(planner, (
            '缺任一声明或声明与实际不符退回前台', '缺任一声明或声明与实际不符不得派发',
            f'指定值或「{UNSPECIFIABLE}」，不缺声明',
        ))
        self.assertNotIn('缺任一项退回前台', planner)
        self.assertNotIn('缺任一项不得派发', planner)
        self.assertIn(f'宿主不接受指定的项写「{UNSPECIFIABLE}」', read('rules/README.md'))
        self.assertIn(UNSPECIFIABLE, between(read('DEPLOYMENT.md'), '#### 不支持时的写法', '#### T3 场景派单示例'))


class FrontReadsRtSingleSourceTests(unittest.TestCase):
    """前台靠必读指向拿到规则，而不是靠岗位文件抄写。"""

    REQUIRED = ('决策权表', '简报', '拆卡与派单', '冻结与调用记录', '失败、恢复与完成', '操作顺序')

    def test_front_role_lists_required_rt_sections(self):
        self.assertEqual(front_required_sections(), list(self.REQUIRED))
        for name in front_required_sections():
            with self.subTest(section=name):
                self.assertTrue(rt_section(name).strip())
        role = read('rules/roles/front/role.md')
        self.assertIn('RT 流程清单之外的部分不需要读', role)
        self.assertNotIn('「决策权表」和「简报」两节', role)
        self.assertNotIn('前台在本文中只需读', read('rules/RT.md'))
        self.assertIn('前台必读的 RT 各节', rt_section('简报'))

    def test_start_prompt_points_to_required_list(self):
        prompt = next(line for line in read('START-HERE.md').splitlines()
                      if line.startswith('> 请接手指定项目，只担任前台。'))
        heading = '前台必读的 RT 各节'
        self.assertIn(f'## {heading}\n', read('rules/roles/front/role.md'))
        self.assertIn(f'role.md 里「{heading}」清单列出的 RT 流程章节', prompt)
        self.assertNotIn('两节', prompt)
        # 提示词只指向清单，不另列节名，免得清单变了又出现两份说法。
        for name in front_required_sections():
            with self.subTest(section=name):
                self.assertNotIn(f'「{name}」', prompt)

    def test_previously_reported_gaps_are_readable_by_front(self):
        corpus = front_corpus()
        items = {
            '续接补派返修同样写三要素': '续接、补派和返修重派同样算',
            '续接补派返修同样派后核实': '每次派发（含续接、补派和返修重派）后',
            '值与记录不一致算缺项': '带的值与记录不一致',
            '实际值注明依据': '注明依据',
            '事后可观测的补记': '拿到回执时补记',
            '相关席位的定义': '相关席位指本次回报涉及的',
            '复用旧键的条件': '参数不变，对账后确认应重试',
            'START 记录': '调用开始前先写一条 START',
            '只有 START 记未知': '只有 START 没有 END',
            '结果未知不盲重放': '结果未知不盲重放写操作',
            '总时限与费用上限': '总时限及资源/费用上限',
            '超时处理': '超时与证据缺口',
            '改名换阶段不清零': '不通过重命名问题或换阶段清零',
            '派单自带预算与停止条件': '预算（总额、已耗、剩余）、超时和停止条件',
            '规划回执字段': '回执另带 `seats`',
            '阻断停线': '阻断后不在原卡内恢复、重派、重冻或重新验收',
        }
        for name, phrase in items.items():
            with self.subTest(item=name):
                self.assertIn(phrase, corpus)

    def test_negative_dropping_a_required_section_loses_rules(self):
        # 反例：必读清单少一节，那一节独有的规则前台就读不到。
        own = [read(f'rules/roles/front/{part}.md') for part in ('role', 'norms', 'handbook')]
        for dropped, phrase in (
            ('拆卡与派单', '带的值与记录不一致'),
            ('冻结与调用记录', '只有 START 没有 END'),
            ('失败、恢复与完成', '参数不变，对账后确认应重试'),
            ('操作顺序', '回执另带 `seats`'),
        ):
            with self.subTest(dropped=dropped):
                kept = [rt_section(name) for name in self.REQUIRED if name != dropped]
                self.assertNotIn(phrase, '\n'.join([*own, daily_use_section(), *kept]))

    def test_front_norms_point_to_rt_instead_of_copying(self):
        norms = read('rules/roles/front/norms.md')
        for copied in (
            DEVIATION_BLOCKS, UNVERIFIED_PASSES, NO_REUSE, CONFLICT_REJECTS, CUMULATIVE,
            '尝试至多', '旧 run 已停', '外部副作用', '去重键', '仅记录（宿主不支持传参）', '`effort_passing`',
            '`actual_model`', '已核实实际生效', '能追溯到本轮运行事件', '`blocked`',
        ):
            with self.subTest(copied=copied):
                self.assertNotIn(copied, norms)
        self.assertEqual(norms.count('以 RT 原文为准，本文不另写'), 3)
        for name in ('拆卡与派单', '冻结与调用记录', '失败、恢复与完成', '操作顺序', '向用户回报三要素'):
            with self.subTest(pointer=name):
                self.assertIn(f'「{name}」', norms)


class DeploymentExampleSeatEvidenceTests(unittest.TestCase):
    """部署示例里每个席位的「已实际传参」都要能由它自己的调用输入作证。"""

    def test_every_seat_claim_is_backed_by_its_own_call(self):
        calls = deployment_calls()
        self.assertEqual(len(calls), 3)
        self.assertEqual([len(seat_claims(call)) for call in calls], [1, 1, 2])
        for call in calls:
            for record in seat_claims(call):
                with self.subTest(call=call['title'], seat=record['seat']):
                    self.assertTrue(record['effort_passing'].startswith(PASSED))
                    self.assertNotIn(record['seat'], unbacked_seats(call, calls))

    def test_negative_one_seat_without_evidence_fails_the_whole_call(self):
        calls = deployment_calls()
        review = calls[2]
        own, dev = review['task'].split('\n')[:2]
        # 验收席位有本次输入为证，开发席位只写了「已实际传参」、没引用自己的调用。
        bare = {**review, 'task': '\n'.join([own, re.sub(r'（传参证据：[^）]*）', '', dev)])}
        self.assertEqual(unbacked_seats(bare, calls), ['开发席位'])

    def test_negative_cited_call_must_really_carry_the_effort(self):
        calls = deployment_calls()
        planner, dev, review = calls
        title = dev['title']
        no_options = {**dev, 'target': {k: v for k, v in dev['target'].items() if k != 'options'}}
        cases = {
            '被引用的调用没带参数': [planner, no_options, review],
            '被引用的调用档位不同': [planner, {**dev, 'target': {**dev['target'],
                                    'options': [{'id': 'effort', 'value': 'low'}]}}, review],
            '被引用的调用换了模型': [planner, {**dev, 'target': {**dev['target'], 'model': 'other'}}, review],
            '引用的调用不存在': [planner, {**dev, 'title': title + '（另一次）'}, review],
        }
        for name, altered in cases.items():
            with self.subTest(case=name):
                self.assertEqual(unbacked_seats(review, altered), ['开发席位'])


class RtSampleSeatEvidenceTests(unittest.TestCase):
    """RT.md 样例里每个席位的「已实际传参」都引用它自己那次派单调用。"""

    def test_every_rt_sample_claim_cites_its_own_call(self):
        claims = rt_sample_claims(read('rules/RT.md'))
        self.assertEqual([seat for seat, _ in claims], ['规划', '开发', '独立验收', '开发', '规划'])
        self.assertEqual({seat for seat, _ in claims}, set(SEAT_NAMES))
        for seat, call in claims:
            with self.subTest(seat=seat):
                self.assertIsNotNone(call)
        self.assertTrue(claims_backed(claims), claims)
        self.assertIn('不能借别次调用作证', rt_examples())

    def test_negative_rt_sample_without_or_borrowing_evidence_fails(self):
        rules = read('rules/RT.md')
        dev_citation = '（传参证据：调用输入记录 call-dev-1，显式带该思考强度）'
        cases = {
            '开发席位样例没有引用': rules.replace(dev_citation, ''),
            '开发席位借用验收调用': rules.replace(dev_citation, dev_citation.replace('call-dev-1', 'call-qa-1')),
            '简报样例没有引用': rules.replace('规划席位引用调用输入记录 `call-planner-1`，其中', '其中'),
            '回执样例只有一个席位有据': rules.replace('开发席位引用调用输入记录 `call-dev-1`，', ''),
        }
        for name, text in cases.items():
            with self.subTest(case=name):
                self.assertNotEqual(text, rules, '反例没有改到任何内容')
                self.assertFalse(claims_backed(rt_sample_claims(text)))


class MinimalInstallReadingTests(unittest.TestCase):
    """只装 rules/、CONSTITUTION.md、VERSION 时，开工要读的文件都拿得到。"""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.installed = pathlib.Path(temp.name)
        for item in installed_files():
            (self.installed / item).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / item, self.installed / item)

    def startup_sources(self):
        roles = [f'rules/roles/{role}/{part}.md' for role in ROLES for part in ('role', 'norms', 'handbook')]
        return [*roles, 'rules/RT.md']

    def test_startup_references_stay_inside_the_installed_set(self):
        self.assertFalse((self.installed / 'OVERVIEW.md').exists())
        for path in self.startup_sources():
            with self.subTest(path=path):
                text = (self.installed / path).read_text(encoding='utf-8')
                self.assertEqual(outside_references(path, text, self.installed), [])

    def test_takeover_prompt_reads_only_installed_files(self):
        prompt = next(line for line in read('START-HERE.md').splitlines()
                      if line.startswith('> 请接手指定项目，只担任前台。'))
        self.assertEqual(outside_references('START-HERE.md', prompt, self.installed), [])
        # 提示词与岗位文件指向同一处，且能解析到安装集里的那一节。
        pointer = '「日常使用」节（了解流程全貌）'
        role = (self.installed / 'rules/roles/front/role.md').read_text(encoding='utf-8')
        self.assertIn(f'规则包入口的{pointer}', prompt)
        self.assertIn(f'[规则包入口](../../README.md)的{pointer}', role)
        entry = (self.installed / 'rules/roles/front/../../README.md').read_text(encoding='utf-8')
        self.assertTrue(entry.startswith('# MAS 规则包：入口与安装'))
        self.assertEqual(entry.splitlines().count('## 日常使用'), 1)

    def test_changelog_records_installed_only_reading(self):
        section = between(read('CHANGELOG.md'), '## 0.9.0 (stable)', '## 0.8.0 (stable)')
        line = next((item for item in section.splitlines() if '只引用安装包内文件' in item), '')
        for phrase in ('前台开工必读', '「日常使用」节', 'OVERVIEW.md', '接手提示词同改'):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, line)

    def test_front_flow_overview_comes_from_the_pack(self):
        role = (self.installed / 'rules/roles/front/role.md').read_text(encoding='utf-8')
        self.assertIn('[规则包入口](../../README.md)的「日常使用」节（了解流程全貌）', role)
        for phrase in ('用户只向前台交代一次', '规划立项、拆卡', '按卡上路线验收', '合并和上线分别记证据'):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, daily_use_section())

    def test_negative_outside_reference_fails(self):
        cases = {
            '点名仓库级文件': ('rules/roles/front/role.md', '开工时读以及仓库的 OVERVIEW.md（了解流程全貌）。', 'OVERVIEW.md'),
            '不带后缀的仓库级文件名': ('rules/roles/dev/role.md', '开工时读 OVERVIEW 了解全貌。', 'OVERVIEW'),
            '链接指到包外': ('rules/roles/qa/role.md', '开工时读[部署](../../../DEPLOYMENT.md)。', '../../../DEPLOYMENT.md'),
            'RT 的阅读行': ('rules/RT.md', '开工前先读 START-HERE.md。', 'START-HERE.md'),
            '链接指向包里不存在的文件': ('rules/roles/planner/role.md', '开工时读[手册](missing.md)。', 'missing.md'),
        }
        for name, (path, line, expected) in cases.items():
            with self.subTest(case=name):
                self.assertIn(expected, outside_references(path, line, self.installed))
        self.assertEqual(outside_references(
            'rules/roles/front/role.md', '开工时读[RT](../../RT.md)与 CONSTITUTION.md、VERSION。', self.installed), [])
