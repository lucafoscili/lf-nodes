import { describe, expect, it, vi } from 'vitest';
import { coverDataUrl } from './cover';

const respond = (body: BodyInit, type: string, status = 200) =>
  vi.stubGlobal('fetch', vi.fn(async () => new Response(body, { status, headers: { 'Content-Type': type } })));

describe('coverDataUrl', () => {
  it('reads an image the browser fetched as a data URL', async () => {
    respond(new Uint8Array([137, 80, 78, 71]), 'image/png');

    const url = await coverDataUrl('https://image.civitai.com/x/cover.png');

    expect(url).toBe('data:image/png;base64,iVBORw==');
  });

  it('refuses an answer that is no image', async () => {
    respond('<html>', 'text/html');

    await expect(coverDataUrl('https://image.civitai.com/x/cover.png')).rejects.toThrow('is no image');
  });

  it('refuses a failed answer', async () => {
    respond('', 'image/png', 404);

    await expect(coverDataUrl('https://image.civitai.com/x/cover.png')).rejects.toThrow('answered 404');
  });
});
