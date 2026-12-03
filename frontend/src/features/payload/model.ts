/** Payload schema types (mirroring the backend) and URL sharing. */

export const FIELD_TYPES = ['u8', 'i8', 'u16', 'i16', 'u32', 'i32', 'f32', 'bool'] as const;
export type FieldType = (typeof FIELD_TYPES)[number];

export const TYPE_SIZE: Record<FieldType, number> = {
  u8: 1,
  i8: 1,
  u16: 2,
  i16: 2,
  u32: 4,
  i32: 4,
  f32: 4,
  bool: 1,
};

export const isInteger = (t: FieldType) => t !== 'f32' && t !== 'bool';

export interface PayloadField {
  name: string;
  type: FieldType;
  scale: number;
  offset: number;
  unit: string | null;
  description: string | null;
  example: number | null;
}

export interface PayloadDefinition {
  name: string;
  description: string | null;
  version: number;
  version_byte: boolean;
  fields: PayloadField[];
}

export interface LayoutRow {
  name: string;
  type: string;
  offset: number;
  size: number;
  physical_min: number | null;
  physical_max: number | null;
  resolution: number | null;
}

export interface GeneratedFile {
  language: 'c' | 'python' | 'typescript';
  filename: string;
  code: string;
}

export interface DesignResponse {
  packed_bytes: number;
  json_bytes: number;
  cbor_bytes: number;
  layout: LayoutRow[];
  sample: Record<string, number | boolean>;
  packed_hex: string;
  max_payload_bytes: number | null;
  warnings: string[];
  files: GeneratedFile[];
}

export const newField = (name: string): PayloadField => ({
  name,
  type: 'u16',
  scale: 1,
  offset: 0,
  unit: null,
  description: null,
  example: null,
});

/** Starting point: a generic environmental sensor (an example, not a product format). */
export const EXAMPLE: PayloadDefinition = {
  name: 'env_sensor',
  description: null,
  version: 1,
  version_byte: true,
  fields: [
    { ...newField('temperature'), type: 'i16', scale: 0.01, unit: '°C', example: 21.5 },
    { ...newField('humidity'), type: 'u8', scale: 0.5, unit: '%', example: 48.5 },
    { ...newField('battery_mv'), type: 'u16', unit: 'mV', example: 3550 },
    { ...newField('door_open'), type: 'bool' },
  ],
};

function toBase64Url(text: string): string {
  const bytes = new TextEncoder().encode(text);
  let bin = '';
  bytes.forEach((b) => (bin += String.fromCharCode(b)));
  return btoa(bin).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

function fromBase64Url(s: string): string {
  const bin = atob(s.replace(/-/g, '+').replace(/_/g, '/'));
  return new TextDecoder().decode(Uint8Array.from(bin, (c) => c.charCodeAt(0)));
}

export function encodeDefinition(d: PayloadDefinition): string {
  return toBase64Url(JSON.stringify(d));
}

/** Parse a shared schema; anything malformed gives null (the page then uses the example). */
export function decodeDefinition(s: string | null): PayloadDefinition | null {
  if (!s) return null;
  try {
    const d = JSON.parse(fromBase64Url(s)) as Partial<PayloadDefinition>;
    if (typeof d.name !== 'string' || !Array.isArray(d.fields)) return null;
    return {
      name: d.name,
      description: typeof d.description === 'string' ? d.description : null,
      version: typeof d.version === 'number' ? d.version : 1,
      version_byte: Boolean(d.version_byte),
      fields: d.fields
        .filter((f): f is PayloadField => !!f && typeof f.name === 'string')
        .map((f) => ({
          ...newField(f.name),
          type: (FIELD_TYPES as readonly string[]).includes(f.type) ? f.type : 'u8',
          scale: typeof f.scale === 'number' && f.scale > 0 ? f.scale : 1,
          offset: typeof f.offset === 'number' ? f.offset : 0,
          unit: typeof f.unit === 'string' ? f.unit : null,
          description: typeof f.description === 'string' ? f.description : null,
          example: typeof f.example === 'number' ? f.example : null,
        })),
    };
  } catch {
    return null;
  }
}

/** Packed size computed locally, so the byte count updates while typing. */
export function packedSize(d: PayloadDefinition): number {
  return (d.version_byte ? 1 : 0) + d.fields.reduce((n, f) => n + TYPE_SIZE[f.type], 0);
}
