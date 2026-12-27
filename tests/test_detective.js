// node --test tests/test_detective.js
const test = require('node:test');
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const vm = require('node:vm');

const source = readFileSync(require.resolve('../app/detective.js'), 'utf8');
const store = new Map();
const localStorage = {
  getItem: key => store.get(key) ?? null,
  setItem: (key, value) => store.set(key, String(value)),
  removeItem: key => store.delete(key)
};
const {build, create, act, stars} = vm.runInNewContext(source + '\nDetective', {localStorage});
// 將 vm 裡的物件轉成目前執行環境的資料，方便比較操作前後的進度。
const snapshot = state => JSON.parse(JSON.stringify(state));
const collect = clue => ({type:'collect', clue});
const ask = ({person, line}) => ({type:'ask', person, line});
const present = ({person, line, clue}) => ({type:'present', person, line, clue});
const accuse = person => ({type:'accuse', person});
const lies = file => file.people.flatMap(({lines}, person) =>
  lines.flatMap(({proof}, line) => proof == null ? [] : [{person, line, clue:proof}]));

function bilingual(pair) {
  assert.ok(Array.isArray(pair));
  assert.equal(pair.length, 2);
  assert.match(pair[0], /[a-z]/i);
  assert.match(pair[1], /[\u3400-\u9fff]/);
}

for (let index=0; index<3; index++) {
  test(`案件 ${index+1} 的 12 種變體都有完整雙語證詞、兩名說謊者與不同物證`, () => {
    const culprits = new Set();
    for (let variant=0; variant<12; variant++) {
      const file = build(index, variant);
      assert.equal(file.people.length, 3);
      assert.equal(new Set(file.people.map(p=>p.name)).size, 3);
      assert.equal(file.clues.length, 4);
      file.clues.forEach(c => bilingual(c.text));
      bilingual(file.solution);
      for (const person of file.people) {
        assert.ok(person.name.trim());
        assert.equal(person.lines.length, 2);
        for (const line of person.lines) {
          bilingual(line.q);
          bilingual(line.answer);
          if (line.confession) bilingual(line.confession);
        }
      }
      const records = lies(file);
      assert.equal(records.length, 2);
      assert.notEqual(records[0].person, records[1].person);
      assert.notEqual(records[0].clue, records[1].clue);
      for (const {clue} of records) assert.ok(Number.isInteger(clue) && clue>=0 && clue<4);
      assert.ok(records.some(r => r.person===file.culprit));
      culprits.add(file.culprit);
    }
    assert.deepEqual([...culprits].sort(), [0,1,2]);
  });

  test(`案件 ${index+1} 每種變體都可拆穿兩人，再指認真兇`, () => {
    for (let variant=0; variant<12; variant++) {
      const file = build(index, variant);
      const state = create(index, variant);
      const records = lies(file);
      for (const record of records) {
        act(state, collect(record.clue));
        act(state, ask(record));
        act(state, present(record));
        act(state, present(record));
      }
      assert.deepEqual([...state.exposed].sort(), Array.from(records, r=>r.person));
      assert.equal(state.mistakes, 0);
      act(state, accuse(file.culprit));
      assert.equal(state.verdict, file.culprit);
    }
  });
}

// 只讀英文物證及改口後的證詞，獨立推算作案條件，不使用變體編號或解答。
function inferFromEnglish(index, file) {
  const evidence = file.clues.map(c=>c.text[0]).join(' ');
  const testimony = Array.from(file.people, p =>
    p.lines.map(line => (line.confession ?? line.answer)[0]).join(' '));
  if (index===0) {
    const [, dial] = evidence.match(/the theft at 11:(\d\d)/);
    const [, drift] = evidence.match(/runs five minutes (slow|fast)/);
    const time = Number(dial) + (drift==='slow' ? 5 : -5);
    return testimony.map(statement=>{
      if (statement.includes('In the lounge')) {
        assert.match(statement, /from eleven until midnight/);
        return false;
      }
      const [, start, end] = statement.match(/from 11:(\d\d) to 11:(\d\d)/);
      return Number(start)<=time && time<=Number(end);
    });
  }
  if (index===1) {
    const [, buttons, collar] = evidence.match(/coat had (\w+) buttons and a (\w+) collar/);
    const coats = [...evidence.matchAll(/(\w+): (\w+) buttons, (\w+) collar/g)];
    assert.equal(coats.length, 3);
    const matches = coats.filter(([, , metal, shape]) => metal===buttons && shape===collar);
    assert.equal(matches.length, 1);
    const colour = matches[0][1].toLowerCase();
    return testimony.map(statement=>{
      const [, worn] = statement.match(/\b(blue|green|grey) (?:coat|one)\b/);
      return worn===colour;
    });
  }
  const [, front, back] = evidence.match(/from (\d+) at the front to (\d+) at the back/);
  const [, empty] = evidence.match(/Seat (\d+) is the only empty seat/);
  const [, direction] = evidence.match(/immediately (behind|in front of) the empty seat/);
  const target = Number(empty) + Math.sign(back-front) * (direction==='behind' ? 1 : -1);
  return testimony.map(statement=>Number(statement.match(/seat (\d+)/i)[1])===target);
}

test('36 局的英文物證與更正後證詞，都能推得符合時間、外套或座位的唯一嫌犯', () => {
  for (let index=0; index<3; index++) {
    for (let variant=0; variant<12; variant++) {
      const file = build(index, variant);
      const matches = inferFromEnglish(index, file);
      const suspects = matches.flatMap((match,i)=>match?[i]:[]);
      assert.deepEqual(suspects, [file.culprit], 'case '+index+', variant '+variant);
      assert.ok(file.solution[0].includes(file.people[suspects[0]].name));
      for (const {person, line, clue} of lies(file)) {
        bilingual(file.people[person].lines[line].confession);
        assert.ok(file.clues[clue].text[0].includes(file.people[person].name));
      }
    }
  }
});

test('正確指認得一星，揭穿兩人及無提示、無失誤集齊物證各加一星，未破案零星', () => {
  const file = build(0, 0);
  const [first, second] = lies(file);
  function play({both=false, all=false, hint=false, mistake=false, wrong=false}={}) {
    const state = create(0, 0);
    state.hint = hint;
    if (all) file.clues.forEach((_,i)=>act(state,collect(i)));
    if (mistake) {
      act(state, ask(first));
      act(state, collect(second.clue));
      act(state, present({...first, clue:second.clue}));
    }
    for (const record of both ? [first,second] : [first]) {
      act(state, ask(record));
      act(state, collect(record.clue));
      act(state, present(record));
    }
    assert.equal(stars(state), 0);
    act(state, accuse(wrong ? (file.culprit+1)%3 : file.culprit));
    return stars(state);
  }
  assert.equal(play(), 1);
  assert.equal(play({both:true}), 2);
  assert.equal(play({all:true}), 2);
  assert.equal(play({both:true,all:true}), 3);
  assert.equal(play({both:true,all:true,hint:true}), 2);
  assert.equal(play({both:true,all:true,mistake:true}), 2);
  assert.equal(play({both:true,all:true,wrong:true}), 0);
});

test('必須問過該句並持有物證，第一次揭謊前不能指認', () => {
  const file = build(0, 0);
  const [lie] = lies(file);
  for (const first of [ask(lie), collect(lie.clue)]) {
    const state = create(0, 0);
    assert.equal(state.caseIndex, 0);
    assert.equal(state.variant, 0);
    assert.equal(state.mistakes, 0);
    assert.equal(state.verdict, null);
    for (const key of ['found','asked','exposed']) assert.deepEqual([...state[key]], []);
    act(state, first);
    act(state, present(lie));
    assert.equal(state.exposed.length, 0);
    act(state, accuse(file.culprit));
    assert.equal(state.verdict, null);
    act(state, collect(lie.clue));
    act(state, ask(lie));
    assert.deepEqual([...state.found], [lie.clue]);
    assert.deepEqual([...state.asked], [lie.person*2+lie.line]);
    act(state, present(lie));
    assert.deepEqual([...state.exposed], [lie.person]);
    act(state, accuse(file.culprit));
    assert.equal(state.verdict, file.culprit);
  }
});

test('同一人的另一句或不同物證不能拆穿謊言，三次失誤後只能最後指認', () => {
  const file = build(1, 7);
  const [lie, other] = lies(file);
  const state = create(1, 7);
  const truth = {...lie, line:1-lie.line};
  for (const record of [lie, truth]) act(state, ask(record));
  for (const id of [lie.clue, other.clue]) act(state, collect(id));
  const wrong = [truth, {...lie, clue:other.clue}, {...truth, clue:other.clue}];
  wrong.forEach((record, i) => {
    act(state, present(record));
    assert.equal(state.mistakes, i+1);
    assert.equal(state.exposed.length, 0);
    if (i<2) {
      act(state, accuse(file.culprit));
      assert.equal(state.verdict, null);
    }
  });
  const locked = snapshot(state);
  act(state, ask(other));
  act(state, collect([0,1,2,3].find(id=>!state.found.includes(id))));
  act(state, present(lie));
  act(state, present(truth));
  assert.deepEqual(snapshot(state), locked);
  const innocent = (file.culprit+1)%3;
  act(state, accuse(innocent));
  assert.equal(state.verdict, innocent);
});

test('指認後所有操作都失效，包括指認編號 0 時', () => {
  const [lie, other] = lies(build(2, 11));
  const state = create(2, 11);
  for (const action of [ask(lie), collect(lie.clue), present(lie), accuse(0)]) act(state, action);
  assert.equal(state.verdict, 0);
  const closed = snapshot(state);
  for (const action of [ask(other), collect(other.clue), present(other), accuse(1)]) {
    act(state, action);
    assert.deepEqual(snapshot(state), closed);
  }
});
