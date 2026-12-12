//#region coverDataUrl
/**
 * A model cover's image as a data URL, fetched by the browser: LF Nodes' save-metadata route takes the image itself
 * and fetches no address. Throws when the address answers with no image, so the caller says why the cover is missing.
 */
export const coverDataUrl = async (url: string): Promise<string> => {
  const response = await fetch(url);
  if (!response.ok) {
    throw new Error(`The cover at ${url} answered ${response.status}.`);
  }
  const type = (response.headers.get('Content-Type') ?? '').split(';')[0].trim().toLowerCase();
  if (!type.startsWith('image/')) {
    throw new Error(`The cover at ${url} is no image (${type || 'no content type'}).`);
  }
  const bytes = new Uint8Array(await response.arrayBuffer());
  let binary = '';
  for (let start = 0; start < bytes.length; start += 0x8000) {
    binary += String.fromCharCode(...bytes.subarray(start, start + 0x8000));
  }
  return `data:${type};base64,${btoa(binary)}`;
};
//#endregion
