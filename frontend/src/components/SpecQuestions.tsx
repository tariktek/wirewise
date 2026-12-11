import { useEffect, useRef, useState } from 'react';
import type { ProductSpec } from '../api/types';
import { useI18n } from '../i18n';

/** The spec writer's questions while the plan waits for the user (phase `asking`). */
export function SpecQuestions({ spec, onAnswer, onCancel }: { spec: ProductSpec; onAnswer: (answers: string[]) => void; onCancel: () => void }) {
  const { L } = useI18n();
  const questions = spec.clarifying_questions ?? [];
  const [answers, setAnswers] = useState<string[]>(() => questions.map(() => ''));
  const box = useRef<HTMLFormElement>(null);
  useEffect(() => {
    box.current?.scrollIntoView({ block: 'nearest', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
    box.current?.querySelector<HTMLInputElement>('input')?.focus({ preventScroll: true });
  }, []);
  const answered = answers.some(value => value.trim());
  return <form ref={box} className="ask" aria-labelledby="ask-title" onSubmit={event => { event.preventDefault(); onAnswer(answers); }}>
    <h2 id="ask-title">{questions.length === 1 ? L.ask.titleOne : L.ask.titleMany(questions.length)}</h2>
    {spec.summary && <p className="ask-summary"><span>{L.ask.understood}</span> {spec.summary}</p>}
    {spec.architecture && <p className="ask-summary"><span>{L.ask.approach}</span> {L.ask.archs[spec.architecture]}{spec.architecture_why ? ` · ${spec.architecture_why}` : ''}</p>}
    {questions.map((question, i) => <div className="ask-q" key={i}>
      <label htmlFor={`answer-${i}`}>{question}</label>
      <input id={`answer-${i}`} type="text" maxLength={300} value={answers[i]} placeholder={L.ask.answer} onChange={event => setAnswers(old => old.map((value, k) => k === i ? event.target.value : value))} />
    </div>)}
    {!!spec.assumptions?.length && <details className="ask-assumptions"><summary>{L.ask.assumptions(spec.assumptions.length)}</summary><ul>{spec.assumptions.map((item, i) => <li key={i}>{item}</li>)}</ul></details>}
    <button className="primary" id="answerGo" type="submit" disabled={!answered}>{L.ask.go}</button>
    <div className="ask-actions">
      <button className="text-button" type="button" onClick={() => onAnswer([])}>{L.ask.skip}</button>
      <button className="text-button" type="button" onClick={onCancel}>{L.ask.cancel}</button>
    </div>
  </form>;
}
