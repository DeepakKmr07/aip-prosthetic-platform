import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const frontendDir = path.resolve(__dirname, '..');
const distDir = path.join(frontendDir, 'dist');
const workerSrc = path.join(frontendDir, 'worker', 'index.js');

const outputRoot = path.join(frontendDir, '.cloudflare', 'output', 'v1');
const workerDir = path.join(outputRoot, 'workers', 'default');
const bundleDir = path.join(workerDir, 'bundle');
const assetsDir = path.join(workerDir, 'assets');

if (!fs.existsSync(distDir)) {
  throw new Error(`Missing build directory: ${distDir}. Run "npm run build" first.`);
}
if (!fs.existsSync(workerSrc)) {
  throw new Error(`Missing Worker entrypoint: ${workerSrc}.`);
}

fs.rmSync(outputRoot, { recursive: true, force: true });
fs.mkdirSync(bundleDir, { recursive: true });
fs.mkdirSync(assetsDir, { recursive: true });

fs.cpSync(distDir, assetsDir, { recursive: true });
fs.copyFileSync(workerSrc, path.join(bundleDir, 'worker.js'));

const rootConfig = {
  producer: { name: 'aip-cf-pack', version: '1.0.0' },
  buildContext: { isPreview: false },
};

const backendOrigin = (process.env.AIP_BACKEND_ORIGIN || '').trim().replace(/\/+$/, '');
const envBindings = {
  ASSETS: { type: 'assets' },
};
if (backendOrigin) {
  envBindings.BACKEND_ORIGIN = { type: 'text', value: backendOrigin };
}

const workerConfig = {
  name: 'aip-studio',
  compatibilityDate: '2026-11-27',
  assets: {
    htmlHandling: 'auto-trailing-slash',
    notFoundHandling: 'single-page-application',
    runWorkerFirst: true,
  },
  env: envBindings,
  manifest: {
    type: 'complete',
    mainModule: 'worker.js',
    modules: {
      'worker.js': { type: 'esm' },
    },
  },
};

fs.writeFileSync(path.join(outputRoot, 'config.json'), JSON.stringify(rootConfig));
fs.writeFileSync(path.join(workerDir, 'worker.config.json'), JSON.stringify(workerConfig));

console.log(`Prepared Cloudflare Build Output v1 cleanly in ${outputRoot}`);
