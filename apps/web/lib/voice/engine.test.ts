import assert from "node:assert/strict";
import { mock, test } from "node:test";
import { TICK_MS, VoiceActivity } from "./activity.ts";
import { VoiceEngine } from "./engine.ts";
import type { Utterance } from "./phrases.ts";

function set(silenceMs = 60_000) {
  const ears: string[] = [];
  const heard: Utterance[] = [];
  let stops = 0;
  let quiet = 0;
  let finish = () => {};
  const engine = new VoiceEngine({
    ears: {
      start: () => ears.push("start"),
      restart: () => ears.push("restart"),
      stop: () => ears.push("stop"),
    },
    speaker: {
      say: () => new Promise((resolve) => (finish = resolve)),
      stop: () => {
        stops += 1;
        finish();
      },
    },
    silenceMs,
    onUtterance: (one) => heard.push(one),
    onSilence: () => (quiet += 1),
    onChange: () => {},
  });
  engine.listen();
  return {
    engine,
    ears,
    heard,
    stops: () => stops,
    quiet: () => quiet,
    said: () => finish(),
  };
}

test("speech cuts the page off, and is marked", async () => {
  const { engine, heard, stops } = set();
  const speaking = engine.speak("Say confirm to order.");
  const before = stops();
  engine.onVoice();
  assert.equal(stops(), before + 1);
  assert.equal(engine.state.phase, "listening");
  await speaking;
  engine.onFinal("confirm", 0.9);
  assert.equal(heard[0]?.over, "Say confirm to order.");
  // The next one was said into silence.
  engine.onFinal("confirm", 0.9);
  assert.equal(heard[1]?.over, null);
  engine.close();
});

test("the page doesn't cut itself off, and forgets its echo", async () => {
  const { engine, heard, ears, said } = set();
  const speaking = engine.speak("Say confirm to order.");
  engine.onPartial("say confirm");
  engine.onFinal("confirm", 0.9);
  assert.equal(engine.state.phase, "speaking");
  said();
  await speaking;
  assert.equal(engine.state.phase, "listening");
  assert.equal(ears.at(-1), "restart");
  assert.deepEqual(heard, []);
  engine.close();
});

test("nothing counts while Genie thinks or the microphone is off", () => {
  const { engine, heard, ears } = set();
  engine.think();
  engine.onFinal("yes", 0.9);
  engine.listen();
  engine.mute(true);
  engine.onFinal("yes", 0.9);
  assert.deepEqual(heard, []);
  engine.listen();
  assert.equal(ears.at(-1), "stop");
  engine.mute(false);
  assert.equal(ears.at(-1), "start");
  engine.close();
});

test("a minute of silence ends it, but not while Genie thinks", () => {
  mock.timers.enable({ apis: ["setTimeout"] });
  const { engine, quiet } = set();
  mock.timers.tick(59_000);
  engine.onVoice();
  mock.timers.tick(59_000);
  engine.think();
  mock.timers.tick(120_000);
  assert.equal(quiet(), 0);
  engine.listen();
  mock.timers.tick(60_000);
  assert.equal(quiet(), 1);
  engine.close();
  mock.timers.reset();
});

test("a voice is noticed within 200 ms, and a fan is not a voice", () => {
  const activity = new VoiceActivity();
  for (let i = 0; i < 50; i++) assert.ok(!activity.hear(0.004));
  let ticks = 1;
  while (!activity.hear(0.1)) ticks += 1;
  assert.ok(ticks * TICK_MS <= 120);
  let pause = 1;
  while (activity.hear(0.004)) {
    assert.ok(!activity.loud);
    pause += 1;
  }
  assert.equal(pause * TICK_MS, 800);

  const windy = new VoiceActivity();
  for (let i = 0; i < 400; i++) windy.hear(0.05);
  assert.ok(!windy.talking);
  assert.ok(!windy.hear(0.06));
});
