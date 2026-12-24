// Dumps the symbol, macro and lookup tables of temml to pydefuddle/data/temml_tables.json.
import { readFileSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

// Every table the Python port reads. The bundle keeps them as module-level constants.
const TABLES = [
	'symbols',
	'ATOMS',
	'NON_ATOMS',
	'ligatures',
	'unicodeAccents',
	'unicodeSymbols',
	'uSubsAndSups',
	'asciiFromScript',
	'smallCaps',
	'stretchyCodePoint',
	'wideHats',
	'digitToNumber',
	'dotsByToken',
	'spaceAfterDots',
	'ptPerUnit',
	'validUnits',
	'xcolors',
	'delimiterSizes',
	'leftToRight',
	'sizeToMaxHeight',
	'globalMap',
	'alignMap',
	'arrowComponent',
	'cdArrowFunctionName',
	'combiningChar',
	'nonStretchyAccents',
	'needsWebkitVerticalShift',
	'needExplicitStretch',
	'fontAliases',
	'textFontFamilies',
	'scriptLevel',
	'stylArray',
	'varNameFonts',
	'boxTags',
	'labelContainers',
	'delimiters',
	'dels',
	'StyleLevel',
	'subOrSupLevel',
	'smalls',
	'narrow',
	'smallNudge',
	'mediumNudge',
	'largeNudge',
	'mathTextSymbols',
	'textSymbols',
	'letters',
	'script',
	'frak',
	'bbb',
	'bold',
	'boldItalic',
	'boldsf',
	'bisf',
	'binLeftCancellers',
	'implicitCommands',
	'htmlRegEx',
	'htmlOrNameRegEx',
	'RGBregEx',
	'rgbRegEx',
	'xcolorHtmlRegEx',
	'leftDelimiterNames',
];

const here = dirname(fileURLToPath(import.meta.url));
const packageDir = join(here, 'node_modules/temml');
const require = createRequire(join(packageDir, 'package.json'));

// temml exports none of its tables, so load a copy of the bundle that does.
const source = readFileSync(join(packageDir, 'dist/temml.mjs'), 'utf8');
// `typeof` does not throw on a name the bundle never declared, so a table that the bundle
// inlines or drops shows up as missing instead of breaking the import.
const entries = TABLES.map((name) => `${name}: typeof ${name} === "undefined" ? null : ${name}`);
const patched = `${source}\nexport const __tables = { ${entries.join(', ')} };
export { _macros, _functions, _environments };\n`;
const module = await import('data:text/javascript;base64,' + Buffer.from(patched).toString('base64'));

const plain = (value) => {
	if (value instanceof Set) return [...value];
	if (value instanceof RegExp) return value.source;
	return value;
};

// A macro body is either a replacement string or a JavaScript function; the port writes the
// functions itself, so record only their names here.
const macros = {};
const macroFunctions = [];
for (const [name, body] of Object.entries(module._macros)) {
	if (typeof body === 'function') {
		macroFunctions.push(name);
	} else {
		macros[name] = body;
	}
}

// Function and environment definitions carry handlers, so record only the properties the
// parser reads before it calls one.
const functions = {};
for (const [name, data] of Object.entries(module._functions)) {
	functions[name] = {
		type: data.type,
		numArgs: data.numArgs,
		argTypes: data.argTypes || null,
		allowedInArgument: data.allowedInArgument,
		allowedInText: data.allowedInText,
		allowedInMath: data.allowedInMath,
		numOptionalArgs: data.numOptionalArgs,
		infix: data.infix,
		primitive: data.primitive,
	};
}
const environments = {};
for (const [name, data] of Object.entries(module._environments)) {
	environments[name] = { type: data.type, numArgs: data.numArgs };
}

const out = {
	version: require(join(packageDir, 'package.json')).version,
	...Object.fromEntries(TABLES.map((name) => [name, plain(module.__tables[name])])),
	macros,
	macroFunctions,
	functions,
	environments,
};
const target = join(here, '../pydefuddle/data/temml_tables.json');
writeFileSync(target, JSON.stringify(out, null, 1) + '\n');
const missing = TABLES.filter((name) => out[name] == null);
if (missing.length > 0) throw new Error(`the bundle inlines or drops: ${missing.join(', ')}`);
for (const [name, value] of Object.entries(out)) {
	console.log(name, typeof value === 'object' ? Object.keys(value).length : JSON.stringify(value));
}
