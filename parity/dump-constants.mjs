// Writes upstream's constants (selectors, element sets, patterns) to pydefuddle/data/constants.json.
import { writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { dirname, join } from 'node:path';

const require = createRequire(import.meta.url);
const constants = require(join(dirname(require.resolve('defuddle')), 'constants.js'));
const encode = value =>
	value instanceof RegExp ? { regex: value.source, flags: value.flags }
	: value instanceof Set ? { set: [...value] }
	: value;
// pydefuddle/constants.py builds the compiled alternations from PARTIAL_SELECTORS.
const isCompiled = value => typeof value?.test === 'function' && !(value instanceof RegExp);
const out = Object.fromEntries(
	Object.entries(constants).filter(([, value]) => !isCompiled(value)).map(([name, value]) => [name, encode(value)])
);
const target = new URL('../pydefuddle/data/constants.json', import.meta.url);
writeFileSync(target, JSON.stringify(out, null, '\t') + '\n');
