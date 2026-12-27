// Presentation only: voice IDs are also persisted in casts.
export const TIMBRE_HELP: Record<string, string> = {
  aiden: 'مجری بااعتمادبه‌نفس', sohee: 'سرزنده و تند', serena: 'راوی نرم‌صدا',
  vivian: 'قصه‌گوی پرشور', ono_anna: 'آرام و ملایم', ryan: 'هم‌صحبت خودمانی',
  dylan: 'جوان و پرانرژی', eric: 'بم و باوقار', uncle_fu: 'پرقدرت و نمایشی'
}

const nativeNames: Record<string, string> = {
  English: 'انگلیسی', Chinese: 'چینی', Korean: 'کره‌ای', Japanese: 'ژاپنی', Persian: 'فارسی',
  French: 'فرانسوی', German: 'آلمانی', Spanish: 'اسپانیایی', Italian: 'ایتالیایی', Arabic: 'عربی'
}

export function writerLabel(label?: string): string {
  return label === 'local model (your endpoint)' ? 'مدل محلی (سرور شما)' : label || 'نامشخص'
}

export function timbreLabel(
  id: string,
  timbres: { id: string; label: string; native?: string }[]
): string {
  const t = timbres.find((x) => x.id === id)
  if (!t) return id
  const name = t.label.replace(/ \(m\)$/, ' (مرد)').replace(/ \(f\)$/, ' (زن)')
  const language = t.native && `زبان مادری: ${nativeNames[t.native] ?? t.native}`
  return [name, TIMBRE_HELP[id], language].filter(Boolean).join(' · ')
}
