// Dumps the lookup tables of mathml-to-latex, and the XML grammar of the parser it
// uses, to pydefuddle/data/mathml_tables.json.
import { readFileSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const TABLES = [
	'allMathOperatorsByChar',
	'allMathOperatorsByGlyph',
	'allMathSymbolsByChar',
	'allMathSymbolsByGlyph',
	'mathNumberByGlyph',
	'vowelsWithAccents',
	'accentToLTXCmd',
	'specialFontChars',
];
const GRAMMAR = [
	'AttlistDecl',
	'CDSect',
	'Comment',
	'elementdecl',
	'EntityDecl',
	'ExternalID_match',
	'Name',
	'NotationDecl',
	'PEReference',
	'PI',
	'QName',
	'Reference',
	'XMLDecl',
];

const packageDir = join(dirname(fileURLToPath(import.meta.url)), 'node_modules/mathml-to-latex');
const require = createRequire(join(packageDir, 'package.json'));

// The package does not export its tables, so load a copy of the module that does.
const importLine = "import { DOMParser } from '@xmldom/xmldom';";
const source = readFileSync(join(packageDir, 'dist/index.mjs'), 'utf8');
if (!source.includes(importLine)) throw new Error('dist/index.mjs does not have the expected import');
const patched = source.replace(importLine, '') + `\nexport { ${TABLES.join(', ')} };\n`;
const module = await import('data:text/javascript;base64,' + Buffer.from(patched).toString('base64'));

const grammar = require(join(dirname(require.resolve('@xmldom/xmldom')), 'grammar.js'));

const out = {
	version: require(join(packageDir, 'package.json')).version,
	...Object.fromEntries(TABLES.map((name) => [name, module[name]])),
	xmlGrammar: Object.fromEntries(GRAMMAR.map((name) => [name, grammar[name].source])),
};
const target = join(dirname(fileURLToPath(import.meta.url)), '../pydefuddle/data/mathml_tables.json');
writeFileSync(target, JSON.stringify(out, null, 1) + '\n');
for (const name of TABLES) console.log(name, Object.keys(out[name]).length);
