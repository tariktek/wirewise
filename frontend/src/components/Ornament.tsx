import { useI18n } from '../i18n';
const items = [
  { id: 'desk', path: 'M3 10h18M5 10v9M19 10v9M8 10V6h8v4' },
  { id: 'projects', path: 'M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z' },
  { id: 'catalog', path: 'M7 7h10v10H7zM10 3v4M14 3v4M10 17v4M14 17v4M3 10h4M3 14h4M17 10h4M17 14h4' },
  { id: 'settings', path: 'M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M4.9 19.1L7 17M17 7l2.1-2.1' },
] as const;
export function Ornament({ active, onSelect }: { active: string; onSelect: (id: string) => void }) {
  const { L } = useI18n();
  return <nav id="orn" aria-label={L.menu.label}>{items.map(item => <button key={item.id} className={active === item.id ? 'cur' : ''} aria-label={L.menu[item.id]} title={L.menu[item.id]} aria-current={active === item.id ? 'page' : undefined} onClick={() => onSelect(item.id)} type="button"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true"><path d={item.path} />{item.id === 'settings' && <circle cx="12" cy="12" r="3" />}</svg></button>)}</nav>;
}
