import { rm } from 'fs/promises';
import path from 'path';

// `node clean.js [SCOPE...]`: `temp` empties the type check's staging folder, `deploy` the committed
// bundle; no scope empties both. The build empties web/deploy only once the type check has passed,
// so a type error leaves the last bundle whole (build-order.test.ts).
const deployRoot = path.resolve('web/deploy');
const scopes = {
  deploy: [
    path.join(deployRoot, 'css'),
    path.join(deployRoot, 'js'),
    path.join(deployRoot, 'assets/fonts'),
    path.join(deployRoot, 'assets/svg'),
    path.join(deployRoot, 'workflow-runner'),
  ],
  temp: [path.resolve('web/temp')],
};

async function clean(names) {
  for (const name of names) {
    if (!Object.hasOwn(scopes, name)) {
      throw new Error(`unknown clean scope "${name}" (known: ${Object.keys(scopes).join(', ')})`);
    }
  }
  console.log('\x1b[31m%s\x1b[0m', `Cleaning ${names.join(' and ')}...`);
  for (const name of names) {
    for (const target of scopes[name]) {
      await rm(target, { recursive: true, force: true });
    }
  }
  console.log('\x1b[32m%s\x1b[0m', 'Clean complete.');
}

const requested = process.argv.slice(2);
clean(requested.length ? requested : Object.keys(scopes)).catch((err) => {
  console.error('\x1b[31m%s\x1b[0m', 'Error during cleanup:', err instanceof Error ? err.message : err);
  process.exitCode = 1;
});
