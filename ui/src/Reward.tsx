import { useState } from 'react'
import { Gift } from 'lucide-react'

export function Reward({ name, count, src, rarity = '', hint, compact = false }: {
  name: string; count: string; src?: string; rarity?: string; hint?: string; compact?: boolean
}) {
  const [failed, setFailed] = useState<string>()
  return <span className={compact ? 'reward-item mini-reward' : 'reward-item'} data-i18n-skip
    title={[`${name} ${count}`, hint].filter(Boolean).join(' · ')}>
    <span className={`reward-icon ${rarity || 'neutral'}`} aria-hidden="true">
      {src && failed !== src ? <img src={src} alt="" loading="lazy" onError={() => setFailed(src)} /> : <Gift size={15} />}
    </span>
    <span className="reward-copy"><strong>{name}</strong><small>{count}</small></span>
  </span>
}

export function prizeImage(category: string, id: number, label: string) {
  if (category === 'hero' || category === 'fragments') return id ? '/api/asset/hero/' + id : undefined
  if (category === 'resource') {
    if (label.startsWith('RelicCraftMaterial_')) return '/api/asset/material/' + label.replace(/_(Rare|Epic|Legendary|Mythical)$/, '')
    if (label.startsWith('Forge_')) return '/api/asset/forge/' + label
    if (label.startsWith('DoubleAscend_')) return '/api/asset/soul/' + label
    if (label && !label.startsWith('Orb_')) return '/api/asset/currency/' + label
  }
  if (category !== 'item') return undefined
  if (/SoulStone$|^Forge.*Charm$|^AutoBattleTicketsX/.test(label)) return '/api/asset/bonus/' + label
  const icon = label.replace(/^RandomChest_([A-Za-z]+)\d+$/, '$1RandomChest')
    .replace(/^Carbon_Rank\d+$/, 'Carbon').replace(/^(HeroRankUpItem|PowerUpItem\w+?)Grade\d+$/, '$1')
    .replace(/^ArtifactRerollItemGrade\d+/, 'RerollItem').replace(/^HeroXpBooster100P_(\d+)Days?$/, 'XpBooster$1Day')
  return /^(SkillUpgradeItem|HeroLevelUpItem|HeroRankUpItem|PowerUpItem|RerollItem|XpBooster|Carbon)|RandomChest$/.test(icon)
    ? '/api/asset/market/' + (icon === 'XpBooster3Day' ? 'XpBooster3Days' : icon) : undefined
}
