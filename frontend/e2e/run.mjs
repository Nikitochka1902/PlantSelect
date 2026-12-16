import { spawn, spawnSync } from 'node:child_process';
import { randomUUID } from 'node:crypto';
import { once } from 'node:events';
import { existsSync } from 'node:fs';
import { createServer } from 'node:net';
import { delimiter, join, resolve } from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';

const frontend = fileURLToPath(new URL('../', import.meta.url));
const project = resolve(frontend, '..');
const defaultPython = join(
  project, '.venv', ...(process.platform === 'win32' ? ['Scripts', 'python.exe'] : ['bin', 'python']),
);
const python = process.env.PLANTSELECT_E2E_PYTHON || (existsSync(defaultPython) ? defaultPython : 'python');
const environment = {
  ...process.env,
  PYTHONPATH: [join(project, 'backend', 'src'), process.env.PYTHONPATH].filter(Boolean).join(delimiter),
  PYTHONUTF8: '1',
};
const schema = 'plantselect_demo_e2e' + randomUUID().replaceAll('-', '').slice(0, 29);
const processes = [];

function databaseCommand(action) {
  const result = spawnSync(python, [join(frontend, 'e2e', 'database.py'), action, schema], {
    cwd: project,
    env: environment,
    encoding: 'utf8',
    timeout: 60_000,
    windowsHide: true,
  });
  if (result.error || result.status !== 0) {
    throw new Error(`Browser test database ${action} failed. ${result.error ?? result.stderr}`);
  }
  return result.stdout.trim();
}

async function findPort() {
  const reservation = createServer();
  reservation.listen(0, '127.0.0.1');
  await once(reservation, 'listening');
  const { port } = reservation.address();
  await new Promise((accept, reject) => {
    reservation.close((error) => error ? reject(error) : accept());
  });
  return port;
}

function start(program, args, env, cwd) {
  const child = spawn(program, args, { cwd, env, stdio: 'inherit', windowsHide: true });
  const complete = new Promise((accept, reject) => {
    child.once('close', (code) => accept(code ?? 1));
    child.once('error', reject);
  });
  complete.catch(() => {});
  const process = { child, complete };
  processes.push(process);
  return process;
}

async function awaitHttp(url, process) {
  const deadline = Date.now() + 30_000;
  while (Date.now() < deadline) {
    if (process.child.exitCode !== null || process.child.signalCode !== null) {
      throw new Error(`Server stopped before becoming available at ${url}`);
    }
    try {
      const response = await fetch(url, { signal: AbortSignal.timeout(1_000) });
      if (response.ok) return;
    } catch {
      // Start-up is complete only after the actual HTTP service responds.
    }
    await delay(200);
  }
  throw new Error(`Server did not become available at ${url}`);
}

async function stop() {
  for (const { child, complete } of [...processes].reverse()) {
    if (child.exitCode === null && child.signalCode === null) child.kill();
    await Promise.race([complete.catch(() => {}), delay(3_000, undefined, { ref: false })]);
  }
}

async function test() {
  if (!environment.PLANTSELECT_TEST_DATABASE_URL) {
    throw new Error('Set PLANTSELECT_TEST_DATABASE_URL to a PostgreSQL test database first');
  }
  let provisioned = false;
  try {
    const seed = JSON.parse(databaseCommand('prepare'));
    provisioned = true;
    const apiPort = await findPort();
    const apiOrigin = `http://127.0.0.1:${apiPort}`;
    const api = start(python, [
      '-m', 'uvicorn', 'plantselect.bootstrap:create_app', '--factory',
      '--host', '127.0.0.1', '--port', String(apiPort),
    ], {
      ...environment,
      PLANTSELECT_DATABASE_URL: seed.databaseUrl,
      PLANTSELECT_INSECURE_COOKIES: '1',
    }, project);
    await awaitHttp(`${apiOrigin}/health/ready`, api);

    const webPort = await findPort();
    const webOrigin = `http://127.0.0.1:${webPort}`;
    const web = start(process.execPath, [
      join(frontend, 'node_modules', 'vite', 'bin', 'vite.js'),
      '--host', '127.0.0.1', '--port', String(webPort), '--strictPort',
    ], { ...environment, PLANTSELECT_API_URL: apiOrigin }, frontend);
    await awaitHttp(webOrigin, web);

    const playwright = start(process.execPath, [
      join(frontend, 'node_modules', '@playwright', 'test', 'cli.js'),
      'test', '-c', 'e2e/playwright.config.ts', ...process.argv.slice(2),
    ], {
      ...environment,
      PLANTSELECT_E2E_BASE_URL: webOrigin,
      PLANTSELECT_E2E_EXPERT_EMAIL: seed.expertEmail,
      PLANTSELECT_E2E_EXPERT_PASSWORD: seed.expertPassword,
    }, frontend);
    process.exitCode = await playwright.complete;
  } finally {
    await stop();
    if (provisioned) databaseCommand('remove');
  }
}

for (const signal of ['SIGINT', 'SIGTERM']) {
  process.once(signal, () => { void stop(); });
}

test().catch((error) => {
  console.error(error.message);
  process.exitCode = 1;
});
