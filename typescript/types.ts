export type Language = 'es' | 'en' | 'fr';
export type AssetRole = 'dialogue' | 'avatar' | 'broll' | 'audio' | 'music';
export interface MusicSettings {
  asset_id: string | null; volume: number; start: number; loop: boolean; ducking: boolean; fade_seconds: number;
}
export interface Settings {
  source_language: 'auto' | Language;
  subtitles: 'off' | 'original' | Language;
  fit: 'contain' | 'crop';
  voice_enhancement: 'off' | 'studio' | 'ai';
  voice_strength: number;
  music: MusicSettings;
}
export interface Segment {
  asset_id: string; start: number; end: number; audio_id?: string | null; audio_start?: number | null; note?: string;
}
export interface Clip { title: string; start: number; end: number }
export interface Caption { start: number; end: number; text: string }
export interface Plan { segments: Segment[]; clips: Clip[]; captions?: Caption[] | null }
export interface TranscriptItem { start: number; end: number; text: string }
export interface Analysis { summary: string; transcript: TranscriptItem[]; highlights: TranscriptItem[]; model?: string }
export interface Beats { times: number[]; bpm: number | null; duration?: number; regularity?: number; notice?: string }
export interface Asset {
  id: string; name: string; stored_name: string; sha256: string; role: AssetRole;
  duration: number; has_audio: boolean; has_video: boolean; analysis?: Analysis; beats?: Beats;
}
export interface Project {
  id: string; name: string; revision: number; briefing: string; settings: Settings; plan: Plan; assets: Asset[];
  messages: { role: 'user' | 'assistant'; content: string }[];
  beat_undo?: { before: Plan; after: Plan };
}
export interface ProjectPatch {
  revision: number; briefing?: string; plan?: Plan;
  settings?: Partial<Omit<Settings, 'music'>> & { music?: Partial<MusicSettings> };
}
export interface Output { name: string; url: string; srt: string | null }
export interface Job {
  id: string; project_id: string; kind: string; status: 'queued' | 'running' | 'done' | 'error';
  message: string; outputs: Output[]; revision?: number; mode?: 'preview' | 'export';
  batch_status?: 'done'|'partial'|'error'; clip_count?: number; results?: CinematicBatchItem[]; clip_ids?: string[]; clip_id?: string; analysis_status?: string;
  embedding_index?: {indexed:number;cached:number;missing_card:number;errors:{clip_id:string;message:string}[]}; embedding_model?:string;
  reply?: string; beat_count?: number; bpm?: number | null;
}
export interface Status {
  providers: { deepseek: boolean; gemini: boolean; deepseek_model: string; gemini_model: string };
  ffmpeg: boolean; inbox: string;
  audio: { voice_ai: boolean; voice_studio: boolean; beats: boolean; engine: string; local: boolean };
}

export type CinematicAxis = 'framing'|'angle'|'camera'|'composition'|'depth'|'focus'|'lighting'|'movement'|'temporal_rhythm'|'editing';
export interface CinematicCard {
 title:string; summary:string; axes:Record<CinematicAxis,string>; subjects:string[]; actions:string[]; setting:string; style:string; mood:string; palette:string[]; audio:string; artifacts:string[]; tags:string[]; suggested_uses:string[]; recreation_prompt:string; uncertainty:string[];
}
export interface CinematicSource { project_id:string; asset_id:string; name:string; sha256:string; start:number; end:number; detector:string }
export interface CinematicClip { id:string; schema_version:number; extraction_version:string; media_sha256:string; media:{duration:number;has_video:boolean;has_audio:boolean}; sources:CinematicSource[]; analysis_status:'pending'|'done'; cinematography:CinematicCard|null }
export interface CinematicSearch { query?:string; mode?:'lexical'|'semantic'|'hybrid'; pid?:string; aid?:string; collection?:string; analyzed?:boolean; minimum?:number; maximum?:number; axes?:Partial<Record<CinematicAxis,string>>; tags?:string[]; offset?:number; limit?:number }
export interface CinematicResults { total:number; offset:number; items:{score:number;clip:CinematicClip}[]; ranking:string; indexed?:number; missing_embeddings?:number }
export interface CinematicBatch { asset_ids:string[]; detection?:{threshold?:number;min_shot_seconds?:number}; analyze?:boolean }
export interface CinematicCollectionInput { name:string; description?:string; clip_ids?:string[] }
export interface CinematicCollection { id:string; name:string; description:string; clip_ids:string[] }
export interface CinematicBatchItem { asset_id:string; status:'done'|'partial'|'error'; clip_ids:string[]; errors:{stage:string;message:string;clip_id?:string}[] }
