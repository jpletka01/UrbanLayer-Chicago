// One icon per concept, everywhere in the new UI (decision Item 75, standard 1). Lucide only (pinned
// lucide-react), 1.5 stroke. A new concept gets one line here before it gets a component.
import {
  ArrowUpToLine, BadgeDollarSign, DraftingCompass, Gavel, Handshake, HardHat, HouseHeart, Lightbulb, PiggyBank, House, BookOpen, Bookmark, Building2, ChartColumn, HandCoins, KeyRound, CircleUser, Download, FileClock, FileText, LandPlot, Layers,
  Footprints, GraduationCap, Hammer, History, ListChecks, LocateFixed, Map as MapIcon, Scale, Megaphone, Plug, Shield, Users, MessageCircle, MessageCircleQuestion, Receipt, Ruler, Search, Square, type LucideIcon,
} from "lucide-react";
import type { NavIcon } from "./destinations";

export const ICON = {
  // destinations
  home: House,
  search: Search,
  discovery: MapIcon,
  saved: Bookmark,
  chat: MessageCircle,
  account: CircleUser,
  // the MCP connector (Items 154-158): /connect, Settings → Connected apps
  connector: Plug,
  // the Profile's tools (icon-only buttons are allowed for these three; Item 75)
  ask: MessageCircleQuestion, // a chat bubble (owner review 2026-11-07), the same "ask" icon as today's ToolTray
  sources: BookOpen,
  export: Download,
  // facts
  units: Building2,
  zoning: LandPlot,
  tax: Receipt,
  pricePerSqft: Ruler,
  floorArea: Layers,
  height: ArrowUpToLine,
  lot: Square,
  pending: FileClock,
  rules: ListChecks,
  sale: BadgeDollarSign,
  walk: Footprints,
  valueOverTime: ChartColumn,
  rent: KeyRound,
  incentives: HandCoins,
  // the Neighborhood tab (Item 102)
  construction: Hammer,
  safety: Shield,
  requests311: Megaphone,
  people: Users,
  schools: GraduationCap,
  // the chat's sources (Phase 8): the code, this lot, around the lot; "on the map"
  code: Scale,
  around: LocateFixed,
  onMap: MapIcon,
  chats: History,
  // the City's required data notice (Item 179), the side panel's strip
  dataTerms: FileText,
  // who you are: the question asked once after a first sign-in (SegmentQuestion; its title uses `account`)
  developer: HardHat,
  architect: DraftingCompass,
  attorney: Gavel,
  broker: Handshake,
  investor: PiggyBank,
  homeowner: HouseHeart,
  curious: Lightbulb,
} satisfies Record<string, LucideIcon>;

export const NAV_ICON: Record<NavIcon, LucideIcon> = {
  home: ICON.home,
  search: ICON.search,
  discovery: ICON.discovery,
  saved: ICON.saved,
  chat: ICON.chat,
};

export const STROKE = 1.5;
