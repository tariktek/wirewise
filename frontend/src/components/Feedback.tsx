import { useState } from 'react';
import { sendFeedback } from '../api/site';
import { useI18n } from '../i18n';

/** 👍/👎 on a finished plan, with an optional comment. The vote is sent at once; a comment is sent with
 * the vote again (the export keeps the last vote per plan). Shown only while the site keeps plans. */
export function Feedback({ runId }: { runId: string }) {
  const { L } = useI18n();
  const [vote, setVote] = useState<'up' | 'down' | null>(null);
  const [comment, setComment] = useState('');
  const [status, setStatus] = useState<'idle' | 'voted' | 'sent' | 'failed'>('idle');
  const send = async (value: 'up' | 'down', text: string) => {
    const ok = await sendFeedback(runId, value, text).catch(() => false);
    setStatus(ok ? (text ? 'sent' : 'voted') : 'failed');
  };
  if (status === 'sent') return <p className="feedback-done" role="status">{L.site.thanks}</p>;
  return <form className="feedback" aria-labelledby="feedback-q" onSubmit={event => { event.preventDefault(); if (vote && comment.trim()) void send(vote, comment.trim()); }}>
    <p id="feedback-q">{L.site.vote}</p>
    <div className="chips">
      {(['up', 'down'] as const).map(value => <button key={value} className="chip" type="button" aria-pressed={vote === value} onClick={() => { setVote(value); void send(value, ''); }}>
        <span aria-hidden="true">{value === 'up' ? '👍' : '👎'}</span> {value === 'up' ? L.site.up : L.site.down}
      </button>)}
    </div>
    {vote && <>
      <label htmlFor="feedback-comment" className="description-label">{L.site.comment}</label>
      <textarea id="feedback-comment" rows={2} maxLength={1000} value={comment} onChange={event => setComment(event.target.value)} />
      <button className="text-button" type="submit" disabled={!comment.trim()}>{L.site.send}</button>
    </>}
    {status === 'voted' && !comment && <p className="feedback-done" role="status">{L.site.thanks}</p>}
    {status === 'failed' && <p role="alert" className="error-message">{L.site.failed}</p>}
  </form>;
}
