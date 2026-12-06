// @vitest-environment node
import { execFileSync } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { expect, it } from 'vitest';

const root = fileURLToPath(new URL('../../../', import.meta.url));
const scripts: Record<string, string> = JSON.parse(
  readFileSync(path.join(root, 'package.json'), 'utf8'),
).scripts;
const cleanScript = fileURLToPath(new URL('./clean.js', import.meta.url));

/** The build's chain, one `yarn NAME ARGS` step at a time. */
const buildSteps = () =>
  scripts.build.split('&&').map((step) => {
    const [yarn, name, ...args] = step.trim().split(/\s+/);
    expect(yarn, `a build step runs through yarn: ${step}`).toBe('yarn');
    expect(scripts[name], `the build's step ${name} is a script`).toBeTypeOf('string');
    return { name, args };
  });

/** Which of web/deploy and web/temp a clean step empties, run on a fixture tree. */
const cleared = (args: string[]) => {
  const command = scripts.clean.trim().split(/\s+/);
  expect(command.slice(0, 2), 'yarn clean runs clean.js').toEqual(['node', './web/src/scripts/clean.js']);
  const fixture = mkdtempSync(path.join(tmpdir(), 'lf-build-order-'));
  try {
    const deployed = path.join(fixture, 'web', 'deploy', 'js', 'lf-nodes.js');
    const staged = path.join(fixture, 'web', 'temp', 'index.js');
    for (const file of [deployed, staged]) {
      mkdirSync(path.dirname(file), { recursive: true });
      writeFileSync(file, '// built\n');
    }
    execFileSync(process.execPath, [cleanScript, ...command.slice(2), ...args], {
      cwd: fixture,
      timeout: 30_000,
    });
    return { deploy: !existsSync(deployed), temp: !existsSync(staged) };
  } finally {
    rmSync(fixture, { recursive: true, force: true });
  }
};

it('type-checks before it empties the committed web/deploy bundle', () => {
  const steps = buildSteps();
  const typeCheck = steps.findIndex((step) => step.name === 'build:ts');
  expect(typeCheck, 'the build type-checks').toBeGreaterThanOrEqual(0);

  const cleans = steps
    .map((step, index) => ({ index, step }))
    .filter(({ step }) => step.name === 'clean')
    .map(({ index, step }) => ({ index, ...cleared(step.args) }));

  const deployClears = cleans.filter((clean) => clean.deploy);
  expect(deployClears.length, 'the build still empties web/deploy of the last bundle').toBeGreaterThan(0);
  for (const clean of deployClears) {
    expect(clean.index, 'web/deploy is emptied only after the type check passed').toBeGreaterThan(typeCheck);
  }
  expect(
    cleans.some((clean) => clean.temp && clean.index < typeCheck),
    'web/temp is emptied before the type check writes into it',
  ).toBe(true);
});

it('cleans everything by default and refuses a scope it does not know', () => {
  expect(cleared([])).toEqual({ deploy: true, temp: true });
  expect(cleared(['temp'])).toEqual({ deploy: false, temp: true });
  expect(cleared(['deploy'])).toEqual({ deploy: true, temp: false });
  expect(() => cleared(['deplyo'])).toThrow(/unknown clean scope "deplyo"/);
});
