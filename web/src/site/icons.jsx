// The site's icons: the same Phosphor look as the workspace (duotone, bold for small glyphs),
// imported one by one so the public pages do not download the workspace's whole icon set.
import { ArrowUpRight as PhArrowUpRight } from '@phosphor-icons/react/dist/csr/ArrowUpRight'
import { ChatCircleText } from '@phosphor-icons/react/dist/csr/ChatCircleText'
import { Check as PhCheck } from '@phosphor-icons/react/dist/csr/Check'
import { CircleNotch } from '@phosphor-icons/react/dist/csr/CircleNotch'
import { Code } from '@phosphor-icons/react/dist/csr/Code'
import { Eye as PhEye } from '@phosphor-icons/react/dist/csr/Eye'
import { FilmStrip } from '@phosphor-icons/react/dist/csr/FilmStrip'
import { GlobeHemisphereWest } from '@phosphor-icons/react/dist/csr/GlobeHemisphereWest'
import { Image as PhImage } from '@phosphor-icons/react/dist/csr/Image'
import { ShieldCheck as PhShieldCheck } from '@phosphor-icons/react/dist/csr/ShieldCheck'
import { Sparkle } from '@phosphor-icons/react/dist/csr/Sparkle'
import { Wallet as PhWallet } from '@phosphor-icons/react/dist/csr/Wallet'

const make = (Glyph, weight = 'duotone') => function SiteIcon({ size = 16, ...props }) {
  return <Glyph size={size} weight={weight} aria-hidden={props['aria-label'] ? undefined : true} {...props}/>
}
export const ArrowUpRight = make(PhArrowUpRight, 'bold')
export const Check = make(PhCheck, 'bold')
export const LoaderCircle = make(CircleNotch, 'bold')
export const MessageSquare = make(ChatCircleText)
export const Code2 = make(Code)
export const Eye = make(PhEye)
export const Film = make(FilmStrip)
export const Globe2 = make(GlobeHemisphereWest)
export const Image = make(PhImage)
export const ShieldCheck = make(PhShieldCheck)
export const Sparkles = make(Sparkle)
export const Wallet = make(PhWallet)
import { Cpu as PhCpu } from '@phosphor-icons/react/dist/csr/Cpu'
import { MagnifyingGlass } from '@phosphor-icons/react/dist/csr/MagnifyingGlass'
import { Calculator as PhCalculator } from '@phosphor-icons/react/dist/csr/Calculator'
export const Cpu = make(PhCpu)
export const Search = make(MagnifyingGlass, 'bold')
export const Calculator = make(PhCalculator)
