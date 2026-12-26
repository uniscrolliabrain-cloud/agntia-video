export type Language = 'es' | 'en' | 'fr';
export type AssetRole = 'dialogue' | 'avatar' | 'broll' | 'audio' | 'music' | 'image';
export interface MusicSettings {
  asset_id: string | null; volume: number; start: number; loop: boolean; ducking: boolean; fade_seconds: number;
}
export interface CaptionStyle {
  template: 'clean' | 'highlight' | 'word';
  color: string; size: number; position: 'bottom' | 'middle' | 'top';
}
export interface Settings {
  source_language: 'auto' | Language;
  subtitles: 'off' | 'original' | Language;
  fit: 'contain' | 'crop';
  format?: 'horizontal' | 'vertical' | 'auto';
  voice_enhancement: 'off' | 'studio' | 'ai';
  voice_strength: number;
  music: MusicSettings;
  caption_style?: CaptionStyle;
}
export interface Segment {
  asset_id: string; start: number; end: number; audio_id?: string | null; audio_start?: number | null; note?: string;
  speed?: number; zoom?: Zoom | null; color?: ColorAdjust | null; fade_in?: number; fade_out?: number; fade_color?: 'black' | 'white';
}
export interface Zoom { start: number; end: number; x: number; y: number }
export interface ColorAdjust { brightness: number; contrast: number; saturation: number }
/** Título o imagen encima del vídeo, en segundos del montaje. x e y son el centro (0-1). */
export interface Overlay {
  id?: string; kind: 'text' | 'image'; text?: string; asset_id?: string | null; start: number; end: number;
  x?: number; y?: number; size?: number; color?: string; box?: boolean; fade?: boolean;
}
export interface Clip { title: string; start: number; end: number }
export interface Caption { start: number; end: number; text: string }
/** start y end son tiempo del archivo original, no del montaje. */
export interface SubtitleWord { text: string; start: number; end: number }
export interface Subtitle { id: string; asset_id: string; start: number; end: number; text: string; words: SubtitleWord[]; edited: boolean }
export interface Plan { segments: Segment[]; clips: Clip[]; captions?: Caption[] | null; subtitles?: Subtitle[] | null; overlays?: Overlay[] }
export type PreparedState = 'pending' | 'ready' | 'error';
export interface StripMeta { count: number; cols: number; rows: number; step: number; frame_width: number; frame_height: number }
export interface Prepared { proxy: PreparedState; wave: PreparedState; strip: PreparedState; image?: PreparedState; errors?: Record<string, string>; strip_meta?: StripMeta }
export interface ChangeStep { type: 'remove' | 'trim' | 'split' | 'insert' | 'move' | 'caption_add' | 'caption_edit' | 'caption_remove' | 'setting' | 'effect' | 'overlay_add' | 'overlay_edit' | 'overlay_remove' | 'overlays_follow' | 'clips' | 'replace'; at: number; text: string; [key: string]: unknown }
export interface Change {
  id: string; seq: number; group: string; actor: 'agent' | 'person'; tool: string; at: string;
  before_revision: number; after_revision: number;
  before: { plan: Plan; settings: Settings } | null; after: { plan: Plan; settings: Settings } | null; steps: ChangeStep[];
}
export interface ChangesPage { cursor: number; changes: Change[] }
export interface TranscriptItem { start: number; end: number; text: string }
export interface Analysis { summary: string; transcript: TranscriptItem[]; highlights: TranscriptItem[]; model?: string }
export interface Beats { times: number[]; bpm: number | null; duration?: number; regularity?: number; notice?: string }
export interface Asset {
  id: string; name: string; stored_name: string; sha256: string; role: AssetRole;
  duration: number; has_audio: boolean; has_video: boolean; width?: number; height?: number; is_image?: boolean; analysis?: Analysis; beats?: Beats;
  prepared?: Prepared;
}
export interface Project {
  id: string; name: string; revision: number; briefing: string; settings: Settings; plan: Plan; assets: Asset[];
  messages: { role: 'user' | 'assistant'; content: string }[];
  beat_undo?: { before: Plan; after: Plan };
  changes?: Change[]; change_seq?: number; seen_groups?: string[];
}
export interface ProjectPatch {
  revision: number; briefing?: string; plan?: Plan;
  settings?: Partial<Omit<Settings, 'music'>> & { music?: Partial<MusicSettings> };
}
export interface Output { name: string; url: string; srt: string | null; ass?: string | null }
export interface Job {
  id: string; project_id: string; kind: string; status: 'queued' | 'running' | 'done' | 'error';
  message: string; outputs: Output[]; revision?: number; mode?: 'preview' | 'export';
  reply?: string; beat_count?: number; bpm?: number | null;
  removed_seconds?: number; cuts?: number; added?: number; blocks?: number; seconds_per_minute?: number; rss_mb?: number;
}
export interface Status {
  providers: { deepseek: boolean; gemini: boolean; deepseek_model: string; gemini_model: string };
  ffmpeg: boolean; inbox: string;
  audio: { voice_ai: boolean; voice_studio: boolean; beats: boolean; engine: string; local: boolean };
}
