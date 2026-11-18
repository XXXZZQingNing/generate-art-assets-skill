import { copyFileSync, mkdirSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const source = resolve(here, '../../skills/generate-art-assets/catalog.json');
const target = resolve(here, '../src/shared/catalog.json');

mkdirSync(dirname(target), { recursive: true });
copyFileSync(source, target);
console.log(`[sync-catalog] copied ${source} -> ${target}`);
