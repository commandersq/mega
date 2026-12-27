import { open, stat } from 'fs/promises';
import { crc32 } from 'zlib';
export const MAX_FILE = 2 * 1024 ** 3, QUOTA = 5 * 1024 ** 3, CHUNK = 4 * 1024 ** 2;
const busy = new Set();
export const received = path => stat(path).then(s => s.size, () => 0);
export async function writeChunk(path, offset, data, crc, total) {
  if (busy.has(path)) throw new Error('busy');
  busy.add(path);
  try {
    const have = await received(path);
    if (offset !== have) throw new Error('offset');
    if (!data.length || data.length > CHUNK || have + data.length > total || total > MAX_FILE) throw new Error('size');
    if (crc32(data) !== crc) throw new Error('checksum');
    const f = await open(path, 'a');
    try { await f.writeFile(data); } finally { await f.close(); }
    return have + data.length;
  } finally { busy.delete(path); }
}
