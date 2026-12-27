"use client";

import type { ProfileResponse, VoiceChoice } from "@twiggy/schemas";
import { useEffect, useState } from "react";
import { Button } from "@/components/primitives/Button";
import { Select } from "@/components/primitives/Field";
import { Icon } from "@/components/primitives/Icon";
import { ErrorNotice } from "@/components/primitives/Notice";
import { useMe, useUpdateProfile, useVoicePhrases } from "@/lib/queries";
import { t } from "@/lib/strings";
import { keepSilenceSeconds, SILENCE, silenceSeconds } from "@/lib/voice/settings";
import { UnfinishedProfile } from "../../UnfinishedProfile";

const CHOICES: VoiceChoice[] = ["default", "female", "male"];

export function VoiceSettings() {
  const { data } = useMe();
  if (!data) return null;
  if (!data.profile) return <UnfinishedProfile />;
  return <Sections profile={data.profile} />;
}

/** Each setting is saved as soon as it is changed. */
function Sections({ profile }: { profile: ProfileResponse }) {
  const save = useUpdateProfile();
  const phrases = useVoicePhrases();
  const [seconds, setSeconds] = useState(SILENCE.usual);
  // Known only in the browser, not when the server prepares the page.
  useEffect(() => setSeconds(silenceSeconds()), []);
  // What was just picked, until the server has it.
  const now = { ...profile, ...(save.isPending ? save.variables : {}) };
  return (
    <div className="grid gap-8 py-8">
      <div className="flex min-h-9 items-center justify-between gap-4">
        <h1 className="text-h2 text-strong">{t.voice.title}</h1>
        <p role="status" className="flex items-center gap-1 text-small text-success">
          {save.isSuccess && (
            <>
              <Icon name="check" />
              {t.saved}
            </>
          )}
        </p>
      </div>
      {save.error && <ErrorNotice>{save.error.message}</ErrorNotice>}
      <div className="flex items-start gap-3">
        <input
          id="voice-enabled"
          type="checkbox"
          checked={now.voice_enabled ?? false}
          onChange={(event) => save.mutate({ voice_enabled: event.target.checked })}
          aria-describedby="voice-enabled-hint"
          className="mt-1 size-4 shrink-0 accent-primary-fill"
        />
        <div>
          <label htmlFor="voice-enabled" className="text-body-strong">
            {t.voice.enable}
          </label>
          <p id="voice-enabled-hint" className="text-muted">
            {t.voice.enableHint}
          </p>
        </div>
      </div>
      <Select
        label={t.voice.choice}
        hint={t.voice.choiceHint}
        value={now.voice_choice ?? "default"}
        onChange={(event) => save.mutate({ voice_choice: event.target.value as VoiceChoice })}
      >
        {CHOICES.map((choice) => (
          <option key={choice} value={choice}>
            {t.voice.choices[choice]}
          </option>
        ))}
      </Select>
      <div className="grid gap-2">
        <div className="flex items-baseline justify-between gap-4">
          <label htmlFor="voice-silence" className="text-body-strong">
            {t.voice.silence}
          </label>
          <output htmlFor="voice-silence" className="tabular-nums">
            {t.voice.seconds(seconds)}
          </output>
        </div>
        <input
          id="voice-silence"
          type="range"
          min={SILENCE.min}
          max={SILENCE.max}
          step={SILENCE.step}
          value={seconds}
          aria-valuetext={t.voice.seconds(seconds)}
          onChange={(event) => {
            const wanted = event.target.valueAsNumber;
            setSeconds(wanted);
            keepSilenceSeconds(wanted);
          }}
          className="h-11 w-full accent-primary-fill sm:h-6"
        />
      </div>
      <section aria-labelledby="voice-phrases" className="grid gap-3">
        <div>
          <h2 id="voice-phrases" className="text-body-strong">
            {t.voice.phrases}
          </h2>
          <p className="text-muted">{t.voice.phrasesHint}</p>
        </div>
        {phrases.error ? (
          <ErrorNotice
            action={
              <Button size="sm" onClick={() => void phrases.refetch()}>
                {t.retry}
              </Button>
            }
          >
            {phrases.error.message}
          </ErrorNotice>
        ) : (
          <ul className="flex min-h-8 flex-wrap gap-2">
            {phrases.data?.phrases.map((phrase) => (
              <li
                key={phrase}
                className="inline-flex h-8 items-center rounded-md border border-strong px-3 text-small"
              >
                {phrase}
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
