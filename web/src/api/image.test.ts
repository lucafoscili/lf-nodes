import { beforeEach, describe, expect, it, vi } from 'vitest';

import { IMAGE_API } from './image';

const mocks = vi.hoisted(() => ({
  callerClientId: undefined as string | undefined,
  fetchApi: vi.fn(),
  log: vi.fn(),
  showError: vi.fn(),
}));

vi.mock('../utils/common', () => ({
  getComfyAPI: () => ({ fetchApi: mocks.fetchApi }),
  getComfyClientId: () => mocks.callerClientId,
  getLfManager: () => ({ log: mocks.log }),
  showComfyError: mocks.showError,
}));

beforeEach(() => {
  mocks.callerClientId = undefined;
  mocks.fetchApi.mockReset();
  mocks.showError.mockReset();
});

describe('a folder outside the allowed folders', () => {
  const refusal =
    "directory: 'D:/private' is outside the folders LF Nodes may read (...); add its folder under 'lf_nodes_roots' in ComfyUI's extra_model_paths.yaml to allow it";

  it.each([
    ['get', () => IMAGE_API.get('D:/private')],
    ['explore', () => IMAGE_API.explore('D:/private', { scope: 'dataset' })],
  ])('is refused on screen with the reason the server gives (%s)', async (_route, call) => {
    mocks.fetchApi.mockResolvedValueOnce({
      status: 403,
      statusText: 'Forbidden',
      text: async () => refusal,
    } as Response);

    const payload = await call();

    expect(payload.status).toBe('error');
    expect(mocks.showError).toHaveBeenCalledWith(refusal);
  });

  it('stays off screen when the folder is merely missing', async () => {
    mocks.fetchApi.mockResolvedValueOnce({
      status: 404,
      statusText: 'Not Found',
      text: async () => 'Directory not found.',
    } as Response);

    await IMAGE_API.get('missing');

    expect(mocks.showError).toHaveBeenCalledTimes(0);
  });
});

describe('image editor processing authority', () => {
  it('sends the current caller separately from processing settings', async () => {
    mocks.callerClientId = 'client-process';
    mocks.fetchApi.mockResolvedValueOnce({
      json: async () => ({ data: '/view?filename=result.png', status: 'success' }),
      status: 200,
    } as Response);
    const settings = {
      context_id: 'C:/ComfyUI/temp/session.json',
      strength: 0.5,
    } as never;

    await IMAGE_API.process('/view?filename=source.png', 'brightness', settings);

    const [, options] = mocks.fetchApi.mock.calls[0];
    const body = options.body as FormData;
    expect(body.get('caller_client_id')).toBe('client-process');
    expect(body.get('context_id')).toBe('C:/ComfyUI/temp/session.json');
    expect(JSON.parse(String(body.get('settings')))).toEqual(settings);
  });

  it('keeps stateless filters context-free while still identifying the caller', async () => {
    mocks.callerClientId = 'client-stateless';
    mocks.fetchApi.mockResolvedValueOnce({
      json: async () => ({ data: '/view?filename=result.png', status: 'success' }),
      status: 200,
    } as Response);

    await IMAGE_API.process('/view?filename=source.png', 'brightness', {} as never);

    const [, options] = mocks.fetchApi.mock.calls[0];
    const body = options.body as FormData;
    expect(body.get('caller_client_id')).toBe('client-stateless');
    expect(body.has('context_id')).toBe(false);
  });

  it('lifts the fetch timeout, since an inpaint can outlast the frontend abort', async () => {
    mocks.fetchApi.mockResolvedValueOnce({
      json: async () => ({ data: '/view?filename=result.png', status: 'success' }),
      status: 200,
    } as Response);

    await IMAGE_API.process('/view?filename=source.png', 'inpaint', {} as never);

    const [, options] = mocks.fetchApi.mock.calls[0];
    expect(options.timeoutMs).toBeNull();
  });
});
