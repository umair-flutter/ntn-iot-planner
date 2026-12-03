import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { useEffect, useMemo, useState, type ReactNode } from 'react';
import { useSearchParams } from 'react-router';

import { apiPost } from '../api/client';
import {
  decodeDefinition,
  encodeDefinition,
  EXAMPLE,
  FIELD_TYPES,
  isInteger,
  newField,
  packedSize,
  type DesignResponse,
  type FieldType,
  type GeneratedFile,
  type PayloadDefinition,
  type PayloadField,
} from '../features/payload/model';

const input =
  'block w-full rounded-md border border-slate-300 bg-white px-2 py-1 text-slate-900 ' +
  'focus:border-sky-600 focus:outline-none focus:ring-2 focus:ring-sky-600/30 ' +
  'dark:border-slate-600 dark:bg-slate-900 dark:text-slate-100';

function useDebounced<T>(value: T, ms: number): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const id = setTimeout(() => setV(value), ms);
    return () => clearTimeout(id);
  }, [value, ms]);
  return v;
}

function Card({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="rounded-lg border border-slate-200 p-4 dark:border-slate-700">
      <h2 className="mb-3 text-lg font-semibold">{title}</h2>
      {children}
    </section>
  );
}

const optNum = (v: number) => (Number.isFinite(v) ? v : null);

function FieldRow({
  f,
  index,
  count,
  onChange,
  onMove,
  onRemove,
}: {
  f: PayloadField;
  index: number;
  count: number;
  onChange: (f: PayloadField) => void;
  onMove: (dir: -1 | 1) => void;
  onRemove: () => void;
}) {
  const int = isInteger(f.type);
  const label = (what: string) => `${what} of field ${index + 1}`;
  return (
    <tr className="border-b border-slate-100 align-top dark:border-slate-800">
      <td className="py-1.5 pr-2">
        <input
          className={`${input} font-mono`}
          value={f.name}
          aria-label={label('Name')}
          onChange={(e) => onChange({ ...f, name: e.target.value })}
        />
      </td>
      <td className="py-1.5 pr-2">
        <select
          className={input}
          value={f.type}
          aria-label={label('Type')}
          onChange={(e) => {
            const type = e.target.value as FieldType;
            onChange(isInteger(type) ? { ...f, type } : { ...f, type, scale: 1, offset: 0 });
          }}
        >
          {FIELD_TYPES.map((t) => (
            <option key={t}>{t}</option>
          ))}
        </select>
      </td>
      <td className="py-1.5 pr-2">
        <input
          type="number"
          step="any"
          min={0}
          className={input}
          value={f.scale}
          disabled={!int}
          aria-label={label('Scale')}
          onChange={(e) => onChange({ ...f, scale: e.target.valueAsNumber })}
        />
      </td>
      <td className="py-1.5 pr-2">
        <input
          type="number"
          step="any"
          className={input}
          value={f.offset}
          disabled={!int}
          aria-label={label('Offset')}
          onChange={(e) => onChange({ ...f, offset: e.target.valueAsNumber || 0 })}
        />
      </td>
      <td className="py-1.5 pr-2">
        <input
          className={input}
          value={f.unit ?? ''}
          maxLength={16}
          aria-label={label('Unit')}
          onChange={(e) => onChange({ ...f, unit: e.target.value || null })}
        />
      </td>
      <td className="py-1.5 pr-2">
        <input
          type="number"
          step="any"
          className={input}
          value={f.example ?? ''}
          placeholder="auto"
          aria-label={label('Example value')}
          onChange={(e) => onChange({ ...f, example: optNum(e.target.valueAsNumber) })}
        />
      </td>
      <td className="whitespace-nowrap py-1.5">
        <button
          type="button"
          className="px-1.5 disabled:opacity-30"
          disabled={index === 0}
          aria-label={`Move field ${f.name} up`}
          onClick={() => onMove(-1)}
        >
          ↑
        </button>
        <button
          type="button"
          className="px-1.5 disabled:opacity-30"
          disabled={index === count - 1}
          aria-label={`Move field ${f.name} down`}
          onClick={() => onMove(1)}
        >
          ↓
        </button>
        <button
          type="button"
          className="px-1.5 text-red-700 disabled:opacity-30 dark:text-red-400"
          disabled={count === 1}
          aria-label={`Remove field ${f.name}`}
          onClick={onRemove}
        >
          ✕
        </button>
      </td>
    </tr>
  );
}

/** Three formats, one measure: plain bars in a single colour, value labels, limit marker. */
function SizeBars({ design }: { design: DesignResponse }) {
  const rows: [string, number, string][] = [
    ['Packed binary', design.packed_bytes, 'fixed layout, generated code below'],
    ['CBOR', design.cbor_bytes, 'self-describing binary, field names included'],
    ['JSON', design.json_bytes, 'text, compact (no spaces)'],
  ];
  const limit = design.max_payload_bytes;
  const max = Math.max(...rows.map((r) => r[1]), limit ?? 0);
  return (
    <div>
      <dl className="space-y-3">
        {rows.map(([name, n, note]) => {
          const over = limit !== null && n > limit;
          return (
            <div key={name}>
              <dt className="flex justify-between text-sm">
                <span className="font-medium">{name}</span>
                <span className="tabular-nums">
                  {over && (
                    <span className="mr-1 font-semibold text-red-700 dark:text-red-400">
                      ▲ over limit ·
                    </span>
                  )}
                  {n} bytes
                </span>
              </dt>
              <dd className="relative mt-1 h-3 rounded-sm bg-slate-100 dark:bg-slate-800">
                <div
                  className="h-3 rounded-sm bg-[#257de0] dark:bg-[#338ced]"
                  style={{ width: `${(100 * n) / max}%` }}
                />
                {limit !== null && (
                  <div
                    className="absolute -top-1 h-5 border-l-2 border-dashed border-slate-900 dark:border-white"
                    style={{ left: `${(100 * limit) / max}%` }}
                    aria-hidden="true"
                  />
                )}
                <span className="sr-only">{note}</span>
              </dd>
              <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">{note}</p>
            </div>
          );
        })}
      </dl>
      {limit !== null && (
        <p className="mt-2 text-xs text-slate-600 dark:text-slate-300">
          Dashed line: your limit of {limit} bytes.
        </p>
      )}
    </div>
  );
}

function CodeTabs({ files }: { files: GeneratedFile[] }) {
  const [active, setActive] = useState(0);
  const [copied, setCopied] = useState(false);
  const file = files[Math.min(active, files.length - 1)];
  if (!file) return null;
  const names = { c: 'C (encoder + decoder)', python: 'Python', typescript: 'TypeScript' };
  const download = () => {
    const url = URL.createObjectURL(new Blob([file.code], { type: 'text/plain' }));
    const a = document.createElement('a');
    a.href = url;
    a.download = file.filename;
    a.click();
    URL.revokeObjectURL(url);
  };
  return (
    <div>
      <div role="tablist" aria-label="Generated code" className="flex flex-wrap gap-1">
        {files.map((f, i) => (
          <button
            key={f.language}
            role="tab"
            type="button"
            aria-selected={i === active}
            onClick={() => setActive(i)}
            className={`rounded-t-md border border-b-0 px-3 py-1.5 text-sm ${
              i === active
                ? 'border-slate-300 bg-slate-100 font-semibold dark:border-slate-600 dark:bg-slate-800'
                : 'border-transparent text-slate-600 dark:text-slate-300'
            }`}
          >
            {names[f.language]}
          </button>
        ))}
      </div>
      <div
        role="tabpanel"
        className="rounded-b-md rounded-tr-md border border-slate-300 dark:border-slate-600"
      >
        <div className="flex items-center justify-between gap-2 border-b border-slate-200 px-3 py-1.5 text-sm dark:border-slate-700">
          <code>{file.filename}</code>
          <span className="flex gap-2">
            <button
              type="button"
              className="underline underline-offset-2"
              onClick={async () => {
                await navigator.clipboard.writeText(file.code);
                setCopied(true);
                setTimeout(() => setCopied(false), 1500);
              }}
            >
              {copied ? 'Copied' : 'Copy'}
            </button>
            <button type="button" className="underline underline-offset-2" onClick={download}>
              Download
            </button>
          </span>
        </div>
        <pre className="max-h-[32rem] overflow-auto p-3 text-xs leading-relaxed">
          <code>{file.code}</code>
        </pre>
      </div>
    </div>
  );
}

export function PayloadPage() {
  const [search, setSearch] = useSearchParams();
  const initial = useMemo(() => decodeDefinition(search.get('s')) ?? EXAMPLE, []); // eslint-disable-line react-hooks/exhaustive-deps
  const [def, setDef] = useState<PayloadDefinition>(initial);
  const [limit, setLimit] = useState<number | null>(() => {
    const n = Number(search.get('max'));
    return Number.isInteger(n) && n > 0 ? n : null;
  });

  const debounced = useDebounced({ def, limit }, 300);

  // Keep the URL in step (replace: typing should not flood the history).
  useEffect(() => {
    const p = new URLSearchParams({ s: encodeDefinition(debounced.def) });
    if (debounced.limit) p.set('max', String(debounced.limit));
    setSearch(p, { replace: true });
  }, [debounced, setSearch]);

  const design = useQuery({
    queryKey: ['payload-design', debounced],
    queryFn: () =>
      apiPost<DesignResponse>('/payload/design', {
        definition: debounced.def,
        max_payload_bytes: debounced.limit,
      }),
    placeholderData: keepPreviousData,
    retry: false,
  });

  const setField = (i: number, f: PayloadField) =>
    setDef((d) => ({ ...d, fields: d.fields.map((x, j) => (j === i ? f : x)) }));
  const move = (i: number, dir: -1 | 1) =>
    setDef((d) => {
      const fields = [...d.fields];
      [fields[i], fields[i + dir]] = [fields[i + dir]!, fields[i]!];
      return { ...d, fields };
    });
  const addField = () =>
    setDef((d) => {
      let k = d.fields.length + 1;
      while (d.fields.some((f) => f.name === `field_${k}`)) k++;
      return { ...d, fields: [...d.fields, newField(`field_${k}`)] };
    });

  const data = design.data;
  const stale = design.isFetching || design.isError;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold">Payload designer</h1>
        <p className="mt-1 max-w-3xl text-sm text-slate-600 dark:text-slate-300">
          Satellite IoT messages are small and every byte costs airtime and battery. Describe your
          message, compare packed binary with CBOR and JSON, and download matching C, Python and
          TypeScript code. Everything is little-endian with no padding.
        </p>
      </div>

      <div className="grid gap-6 xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <Card title="Message fields">
          <div className="mb-4 grid gap-3 sm:grid-cols-4">
            <label className="block text-sm sm:col-span-2">
              <span className="font-medium">Schema name</span>
              <input
                className={`${input} mt-1 font-mono`}
                value={def.name}
                onChange={(e) => setDef({ ...def, name: e.target.value })}
              />
            </label>
            <label className="block text-sm">
              <span className="font-medium">Version</span>
              <input
                type="number"
                min={0}
                max={255}
                className={`${input} mt-1`}
                value={def.version}
                onChange={(e) => setDef({ ...def, version: e.target.valueAsNumber || 0 })}
              />
            </label>
            <label className="flex items-end gap-2 pb-1.5 text-sm">
              <input
                type="checkbox"
                checked={def.version_byte}
                onChange={(e) => setDef({ ...def, version_byte: e.target.checked })}
              />
              Version byte first
            </label>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full min-w-[760px] table-fixed text-left text-sm">
              <colgroup>
                <col className="w-[28%]" />
                <col className="w-24" />
                <col />
                <col />
                <col className="w-20" />
                <col />
                <col className="w-24" />
              </colgroup>
              <caption className="sr-only">Payload fields in byte order</caption>
              <thead className="text-slate-600 dark:text-slate-300">
                <tr>
                  <th scope="col" className="pb-1 font-medium">
                    Name
                  </th>
                  <th scope="col" className="pb-1 font-medium">
                    Type
                  </th>
                  <th
                    scope="col"
                    className="pb-1 font-medium"
                    title="physical = raw × scale + offset"
                  >
                    Scale
                  </th>
                  <th scope="col" className="pb-1 font-medium">
                    Offset
                  </th>
                  <th scope="col" className="pb-1 font-medium">
                    Unit
                  </th>
                  <th scope="col" className="pb-1 font-medium">
                    Example
                  </th>
                  <th scope="col" className="pb-1">
                    <span className="sr-only">Actions</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {def.fields.map((f, i) => (
                  <FieldRow
                    key={i}
                    f={f}
                    index={i}
                    count={def.fields.length}
                    onChange={(nf) => setField(i, nf)}
                    onMove={(dir) => move(i, dir)}
                    onRemove={() =>
                      setDef((d) => ({ ...d, fields: d.fields.filter((_, j) => j !== i) }))
                    }
                  />
                ))}
              </tbody>
            </table>
          </div>
          <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
            <button
              type="button"
              onClick={addField}
              disabled={def.fields.length >= 64}
              className="rounded-md border border-slate-300 px-3 py-1.5 text-sm font-medium hover:bg-slate-100 dark:border-slate-600 dark:hover:bg-slate-800"
            >
              + Add field
            </button>
            <span className="text-sm text-slate-600 dark:text-slate-300">
              Integer fields carry <code>raw × scale + offset</code>, e.g. scale 0.01 for hundredths
              of a degree.
            </span>
          </div>
        </Card>

        <div className="space-y-6">
          <Card title="Size">
            <p className="mb-3 text-3xl font-semibold tabular-nums">
              {packedSize(def)} bytes{' '}
              <span className="text-base font-normal text-slate-600 dark:text-slate-300">
                packed
              </span>
            </p>
            <label className="mb-4 block text-sm">
              <span className="font-medium">Warn above</span>
              <span className="text-slate-500 dark:text-slate-400"> (bytes, optional)</span>
              <input
                type="number"
                min={1}
                max={65535}
                className={`${input} mt-1 max-w-40`}
                value={limit ?? ''}
                placeholder="no limit"
                onChange={(e) => setLimit(optNum(e.target.valueAsNumber))}
              />
              <span className="mt-0.5 block text-xs text-slate-500 dark:text-slate-400">
                Use the maximum payload from your operator&apos;s documentation. No limit is built
                in.
              </span>
            </label>
            {design.isError && (
              <p
                role="alert"
                className="mb-3 rounded-md border border-orange-300 bg-orange-50 p-2 text-sm text-orange-950 dark:border-orange-800 dark:bg-orange-950 dark:text-orange-100"
              >
                ✕ {design.error.message}
              </p>
            )}
            {data && (
              <div className={stale ? 'opacity-60' : undefined} aria-busy={design.isFetching}>
                <SizeBars design={data} />
                {data.warnings.length > 0 && (
                  <ul className="mt-3 space-y-1 rounded-md border border-amber-300 bg-amber-50 p-2 text-sm text-amber-950 dark:border-amber-700 dark:bg-amber-950 dark:text-amber-100">
                    {data.warnings.map((w) => (
                      <li key={w}>▲ {w}</li>
                    ))}
                  </ul>
                )}
                <p className="mt-3 text-sm">
                  Example message:{' '}
                  <code className="break-all rounded bg-slate-100 px-1 dark:bg-slate-800">
                    {data.packed_hex}
                  </code>
                </p>
              </div>
            )}
          </Card>

          {data && (
            <Card title="Byte layout">
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm tabular-nums">
                  <thead className="text-slate-600 dark:text-slate-300">
                    <tr>
                      <th scope="col" className="pb-1 font-medium">
                        Bytes
                      </th>
                      <th scope="col" className="pb-1 font-medium">
                        Field
                      </th>
                      <th scope="col" className="pb-1 font-medium">
                        Range
                      </th>
                      <th scope="col" className="pb-1 font-medium">
                        Step
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {def.version_byte && (
                      <tr className="border-t border-slate-100 dark:border-slate-800">
                        <td className="py-1">0</td>
                        <td>version (u8)</td>
                        <td>= {def.version}</td>
                        <td />
                      </tr>
                    )}
                    {data.layout.map((r) => (
                      <tr key={r.name} className="border-t border-slate-100 dark:border-slate-800">
                        <td className="py-1">
                          {r.size === 1 ? r.offset : `${r.offset}–${r.offset + r.size - 1}`}
                        </td>
                        <td>
                          <code>{r.name}</code> ({r.type})
                        </td>
                        <td>
                          {r.physical_min === null
                            ? r.type === 'bool'
                              ? 'true / false'
                              : 'IEEE-754 float'
                            : `${fmt(r.physical_min)} … ${fmt(r.physical_max!)}`}
                        </td>
                        <td>{r.resolution === null ? '' : fmt(r.resolution)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Card>
          )}
        </div>
      </div>

      {data && (
        <Card title="Generated code">
          <CodeTabs files={data.files} />
        </Card>
      )}
    </div>
  );
}

const fmt = (x: number) =>
  Number(x.toPrecision(10)).toLocaleString(undefined, { maximumFractionDigits: 10 });
