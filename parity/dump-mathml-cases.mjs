// Writes tests/parity/mathml_cases.json: MathML inputs with the output of mathml-to-latex.
import { readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { dirname, join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const repo = join(here, '..');
const require = createRequire(import.meta.url);
const { MathMLToLaTeX } = await import(
	pathToFileURL(join(here, 'node_modules/mathml-to-latex/dist/index.mjs')).href
);
const { parseHTML } = require('linkedom');
const { JSDOM } = require('jsdom');
const tables = JSON.parse(readFileSync(join(repo, 'pydefuddle/data/mathml_tables.json'), 'utf8'));

const cases = [];
const seen = new Set();
function add(group, input) {
	if (seen.has(input)) return;
	seen.add(input);
	let output = null;
	try {
		output = MathMLToLaTeX.convert(input);
	} catch {
		// null records that the package throws.
	}
	cases.push({ group, input, output });
}
const math = (group, ...bodies) => bodies.forEach((body) => add(group, `<math>${body}</math>`));

const escape = (text) => text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
function addTable(group, keys, render) {
	for (let i = 0; i < keys.length; i += 25) {
		math(group, `<mtable>${keys.slice(i, i + 25).map(render).join('')}</mtable>`);
	}
}
for (const [name, table] of Object.entries(tables)) {
	if (['version', 'xmlGrammar', 'accentToLTXCmd'].includes(name)) continue;
	const keys = Object.keys(table);
	for (const tag of ['mo', 'mi', 'mn', 'mtext']) {
		if (tag === 'mn' && name !== 'mathNumberByGlyph') continue;
		if (tag === 'mtext' && name.endsWith('ByChar')) continue;
		addTable(`table ${name}`, keys, (key) => `<${tag}>${escape(key)}</${tag}>`);
	}
	if (name.endsWith('ByChar')) addTable(`table ${name}`, keys, (key) => `<mo>${key}</mo>`);
}

const x = '<mi>x</mi>';
const y = '<mi>y</mi>';
const z = '<mn>2</mn>';
const row = `<mrow>${x}<mo>+</mo>${y}</mrow>`;
const cell = (body, attrs = '') => `<mtd${attrs}>${body}</mtd>`;
const table = `<mtable><mtr>${cell(x)}${cell(y)}</mtr><mtr>${cell(z)}${cell(row)}</mtr></mtable>`;

const variants = [
	'normal', 'bold', 'italic', 'bold-italic', 'double-struck', 'bold-fraktur', 'script', 'bold-script', 'fraktur',
	'sans-serif', 'bold-sans-serif', 'sans-serif-italic', 'sans-serif-bold-italic', 'monospace', 'unknown', '',
];
for (const variant of variants) {
	math('mathvariant', `<mi mathvariant="${variant}">x</mi>`, `<mi mathvariant="${variant}">α</mi>`);
	math('mathvariant', `<mi mathvariant="${variant}">é</mi>`, `<mtext mathvariant="${variant}">a b1, é!</mtext>`);
}
math('token', '<mi/>', '<mi mathvariant="bold"/>', '<mi>sin</mi>', '<mi>𝐀</mi>', '<mi>K</mi>', '<mi>ſ</mi>', '<mi>𝔸𝔹</mi>');
math('token', '<mn>1,000.5</mn>', '<mn> ½ </mn>', '<mo>lim</mo>', '<mo/>', '<ms>text</ms>', '<mglyph/>', '<mtext/>');
math('token', '<mi>constructor</mi>', '<mo>toString</mo>', '<mn>__proto__</mn>', '<mtext>日本語 ok</mtext>');
math('token', '<mtext>K ſ 𝐀b</mtext>', '<mi>x<mn>1</mn>y</mi>', 'loose text', `loose${x}text`);

const spaces = [' ', '  ', '\t', '\n', '\r\n', '\u00a0', '\u2009', '\u200b', '\ufeff', '\u0085', '\u2028', '\u2029', '\u001c'];
for (const space of spaces) {
	for (const tag of ['mi', 'mo', 'mn', 'mtext']) {
		math('whitespace', `<${tag}>${space}</${tag}>`, `<${tag}>${space}a${space}${space}b${space}</${tag}>`);
	}
	math('whitespace', `${space}<mrow>${space}${x}${space}${y}${space}</mrow>${space}`);
	math('whitespace', `<mfenced open="${space}(" close="${space}">${x}</mfenced>`);
	add('whitespace', `${space}<math${space}display="block"${space}>${x}</math>${space}`);
	add('whitespace', `<math>${x}</math${space}>`);
	add('whitespace', `<math>${x}</math${space}a>`);
	add('whitespace', `<math>${x}<mrow>${y}</mrow${space}${x}></math>`);
}

const entities = [
	'&amp;', '&lt;', '&gt;', '&quot;', '&apos;', '&nbsp;', '&alpha;', '&sum;', '&unknown;', '&#8721;', '&#x2211;', '&#X2211;',
	'&#x1D400;', '&#119808;', '&#xD835;&#xDC00;', '&#xD835;', '&#0;', '&#x0;', '&#1114112;', '&#x7FFFFFFF;', '&#xFFFFFFFF;',
	'&#99999999999999999999;', `&#${'9'.repeat(400)};`, '&#x' + 'F'.repeat(300) + ';', '&#;', '&#x;', '&#xZZ;', '&#12a;', '&', '&&',
	'&amp', '&;', '& amp;', '&1a;', '&é;', '&amp;amp;', '&amp;#x2211;', '&_a;', '&a.b;', '&attribute_missed;',
];
for (const entity of entities) {
	for (const tag of ['mi', 'mo', 'mtext']) math('entity', `<${tag}>${entity}</${tag}>`);
	math('entity', `<mo>a${entity}b</mo>`, `<mfenced open="${entity}" close="${entity}" separators="${entity}">${x}${y}${z}</mfenced>`);
}

for (const tag of ['math', 'msqrt', 'mfenced', 'mfrac', 'mroot', 'maction', 'menclose', 'merror', 'mphantom', 'msup', 'msub',
	'msubsup', 'mmultiscripts', 'munderover', 'mtable', 'mtr', 'mtd', 'mover', 'munder', 'mrow', 'mspace', 'mpadded', 'void',
	'mstyle', 'semantics', 'mlabeledtr', 'none', 'mprescripts', 'Mi', 'constructor', 'toString', 'valueOf', '__proto__',
	'hasOwnProperty', 'isPrototypeOf', 'propertyIsEnumerable', 'toLocaleString', '__defineGetter__', '__defineSetter__',
	'__lookupGetter__', '__lookupSetter__']) {
	for (const children of ['', x, x + y, row + z, '<mrow><mi>α</mi><mi></mi></mrow>' + z, x + y + z, row + row + row, x + y + z + row,
		x + y + z + row + x, '<mrow><mi>𝔽</mi><mi/></mrow>' + z + z]) {
		math('element', `<${tag}>${children}</${tag}>`);
	}
}

const thicknesses = ['', '0', '0pt', '0.0', '-0', '1', '2', '2.5', '-1', '.5', '5.', 'thin', 'medium', 'thick', ' Thick ', '2PT', '2 pt', '1px',
	'3px', '50%', '100%', '33.333%', '1em', '1.50ex', '7foo', 'abc', '1e3', '0.0000001', '0.0000001pt', '0.00000123pt', '0.000001pt',
	'1234567890123456789012345pt', '123456789012345678901pt', '12345678901234567890', '0.00012', '0.000125', '-0.000125', '1.005px',
	'9'.repeat(400) + 'pt', '9'.repeat(400), '-' + '9'.repeat(400), '100000.123456789cm', '１pt', 'linethickness'];
for (const value of thicknesses) math('mfrac', `<mfrac linethickness="${value}">${x}${y}</mfrac>`);
for (const value of ['true', 'false', '', 'bevelled']) {
	math('mfrac', `<mfrac bevelled="${value}">${x}${y}</mfrac>`, `<mfrac bevelled="${value}">${row}<mi>𝔸</mi></mfrac>`);
}

for (const type of ['toggle', '', 'statusline', 'actiontype']) {
	math('maction', `<maction actiontype="${type}"/>`, `<maction actiontype="${type}">${x}${y}</maction>`);
}
for (const notation of ['', 'longdiv', 'actuarial', 'radical', 'box', 'roundedbox', 'circle', 'left', 'right', 'top', 'bottom',
	'updiagonalstrike', 'downdiagonalstrike', 'verticalstrike', 'horizontalstrike', 'updiagonalarrow', 'madruwb', 'phasorangle',
	'box circle', 'constructor']) {
	math('menclose', `<menclose notation="${notation}">${x}${row}</menclose>`);
}
math('mspace', '<mspace linebreak="newline"/>', '<mspace linebreak="auto"/>', '<mspace width="1em"/>', `${x}<mspace linebreak="newline"/>${y}`);
for (const accent of ['^', '¯', '_', '⏞', '⏟', '→', '˙', '~', '&#x23DE;', '&#x5E;', '&amp;#x5E;', '&amp;#xAF;', 'ˆ', '‾', '-', 'x']) {
	math('accent', `<mover>${x}<mo>${accent}</mo></mover>`, `<munder>${row}<mo>${accent}</mo></munder>`);
}

const pre = '<mprescripts/>';
const none = '<none/>';
math('mmultiscripts', ...[
	x + pre, x + pre + y + z, x + y + z + pre + z + y, x + none + y, x + y + none + none + z, x + none + none + pre + none + none,
	x + y + z + y + z + pre + y + z + z, row + y + pre + none + z, '<mi/>' + y, pre + y, x + y + pre + z + pre + y + y,
	'<mi>𝔸</mi>' + y, x + '<mi/>' + y,
].map((body) => `<mmultiscripts>${body}</mmultiscripts>`));

const fences = ['(', ')', '[', ']', '{', '}', '|', '||', '‖', '∥', '⟨', '⟩', '', '.', '/'];
for (const open of fences) {
	for (const close of fences) {
		math('mfenced', `<mfenced open="${open}" close="${close}">${x}${y}</mfenced>`);
		math('mfenced', `<mfenced open="${open}" close="${close}">${table}</mfenced>`);
		math('fences', `<mo>${open}</mo>${x}<mo>+</mo>${y}<mo>${close}</mo>`, `<mrow><mo>${open}</mo>${table}<mo>${close}</mo></mrow>`);
	}
	math('fences', `<mo>${open}</mo>${x}<msub><mo>${open}</mo>${y}</msub>`);
	math('fences', `<mo>${open}</mo>${x}<msubsup><mrow><mo> ${open} </mo></mrow>${y}${z}</msubsup><mo>${open}</mo>`);
	math('fences', `<mo>${open}</mo>${x}<mover><mo>${open}</mo>${y}</mover>`);
}
for (const separators of ['', ',', ';', ',;', '|𝔸.', ' ', 'separators']) {
	math('mfenced', `<mfenced separators="${separators}">${x}${y}${z}${x}${y}</mfenced>`);
	math('mfenced', `<mfenced separators="${separators}"/>`, `<mfenced separators="${separators}">${x}</mfenced>`);
}
const mo = (text) => [...text].map((c) => (/\w/.test(c) ? `<mi>${c}</mi>` : `<mo>${c}</mo>`)).join('');
math('fences', ...['((a)', '(a))', '()', '(', ')(', '([a)]', '|a|b|', '|a|b|c|', '|(a|)', '(|a)|', '‖a‖‖b‖', '|‖a|‖', '{(a]b)', '|((a|', '(a|b)']
	.map(mo));
math('fences', `<mrow>${mo('(a')}</mrow>${mo('b)')}`, `<msup>${mo('(')}${mo(')')}</msup>`, `<mfrac>${mo('()')}</mfrac>`);
math('fences', `<mo>|</mo><msup/><msup><mrow/>${z}</msup><mo>|</mo>`);

const align = (columns, attrs = '') =>
	`<mtable${attrs}><mtr>${columns.map((c) => cell(x, c ? ` columnalign="${c}"` : '')).join('')}</mtr></mtable>`;
math('table', table, `<mrow>${table}</mrow>`, `<mtable><mtr>${cell(table)}</mtr></mtable>`, `<mfenced open="(">${row}${table}</mfenced>`);
math('table', align(['right', 'left']), align(['left']), align([], ' columnalign=" right   left "'), align(['left'], ' columnalign="right"'));
math('table', `<mtable><mtr columnalign="right\tleft">${cell(x)}</mtr></mtable>`, `<mtable><mlabeledtr columnalign="right left"/></mtable>`);
math('table', `<mtr>${cell(x)}${cell(y)}</mtr>`, `<mtd>${x}</mtd>`, `<mtable innerTable="a">${x}</mtable>`, '<mtable/>');
math('table', `<mfenced><mtr>${cell(table)}</mtr></mfenced>`, `<mtable><mtr>${cell(`<mtr>${cell(x)}</mtr>`)}</mtr></mtable>`);
math('table', `<mtable><mtr>${cell(`<math>${table}</math>`)}</mtr></mtable>`);
for (const close of ['', '<mo/>', '<mo> </mo>', '<mo>}</mo>', '<mo>.</mo>', x, '<mo/>' + x]) {
	math('cases', `<mrow><mo>{</mo>${table}${close}</mrow>`, `<mrow><mo> { </mo>${table}${close}</mrow>`, `<mo>{</mo>${table}${close}`);
}
math('cases', `<mrow><mi>{</mi>${table}</mrow>`, `<mrow><mo>{</mo><mrow>${table}</mrow></mrow>`);

const math1 = `<math>${x}</math>`;
[
	'', ' ', 'text', 'a<b', '<', '<>', '</', '</>', '</math>', '<math', '<math>', '<math/>', '<math/', '<math /', '<math / >', '<mi>x</mi>',
	`<div>${math1}${math1}</div>`, math1 + math1, `a${math1}`, `${math1}a`, `${math1}a<b`, `${math1}</math>`, `${math1}</math></math>`,
	`${math1}</math>${x}`, `${math1}</math></math>${x}`, `${math1}</math><mi`, `${math1}<!-- c -->`, `<!-- c -->${math1}`, `${math1}<![CDATA[a]]>`,
	`<math>${x}</mi>`, `<math>${x}</Math>`, '<math><mi>x</math></mi>', '<math><mi>x</math>', `<math><math>${x}</math>${y}</math>`,
	`<MATH>${x}</MATH>`, `<mml:math><mml:mi>x</mml:mi></mml:math>`, `<m:math>${x}</m:math>`, `<m:math xmlns:m="u"><m:mi>x</m:mi></m:math>`,
	`<math xmlns:m="u"><m:mi>x</m:mi>${y}</math>`, `<math xmlns:m=""><m:mi>x</m:mi></math>`, `<math xmlns="a" xmlns:b="a">${x}</math>`,
	`<math xlink:href="a">${x}</math>`, `<math xmlns:xlink="b" xlink:href="a">${x}</math>`, `<math xml:lang="en">${x}</math>`,
	`<math xmlns:xml="a" xml:lang="en">${x}</math>`, `<math xmlns="http://www.w3.org/2000/xmlns/">${x}</math>`, `<xmlns>${math1}</xmlns>`,
	`<math xmlns:a="u" xmlns:b="u" a:q="1" b:q="2">${x}</math>`, `<math a="1" a="2">${x}</math>`, `<math a="<">${x}</math>`, `<a:b:c/>`,
	`<!DOCTYPE math>${math1}`, `<!doctype math>${math1}`, `<!DOCTYPE>${math1}`, `<!DOCTYPE math SYSTEM "a">${math1}`,
	`<!DOCTYPE math PUBLIC "a" "b">${math1}`, `<!DOCTYPE math PUBLIC "a">${math1}`, `<!DOCTYPE math PUBLIC "é" "b">${math1}`,
	`<!DOCTYPE math [ <!ENTITY a "b"> <!ELEMENT math (mi)> <!ATTLIST math a CDATA #IMPLIED> <!NOTATION n SYSTEM "a"> <!-- c --> <?p i?> %a; ]>${math1}`,
	`<!DOCTYPE math [ <!ENTITY a> ]>${math1}`, `<!DOCTYPE math [ a ]>${math1}`, `<!DOCTYPE math [ ${math1}`, `<!DOCTYPE math a>${math1}`,
	`<!DOCTYPE a:b:c>${math1}`, `<!DOCTYPE math><!DOCTYPE math>${math1}`, `<!DOCTYPE math `, `${math1}<!DOCTYPE math>`, `<!X>${math1}`,
	`<?xml version="1.0"?>${math1}`, `<?xml version="1.0" encoding="utf-8" standalone="yes" ?>${math1}`, `<?xml?>${math1}`,
	` <?xml version="1.0"?>${math1}`, `<?xml version="a"?>${math1}`, `<?p?>${math1}`, `<?p i ?>${math1}`, `<?1?>${math1}`, `<?p${math1}`,
].forEach((input) => add('malformed', input));
math('malformed', '<mi>x<!-- c --></mi>', '<mi><!-- c -->x</mi>', '<mi><![CDATA[x]]></mi>', '<mi>a<![CDATA[]]></mi>', '<mi><?p i?>x</mi>');
math('malformed', '<mi><!-- a -- b --></mi>', '<mi><!-- a', '<mi><![CDATA[a</mi>', '<mi>a < b</mi>', '<mi>a<b</mi>', '<mi>a>b</mi>', '<mi>a<1</mi>');
math('malformed', '<mi>a<<</mi>', '<1>', '<mi/a>', `<mi / >${x}`, '<mi / a>', '<mi>\ufffd</mi>', '<mi>\u0001</mi>', '<!-- \u0001 -->', '<é.-·1>x</é.-·1>');
for (const attr of [
	'open', 'open=', 'open= ', 'open close', 'open close="]"', 'open=[', 'open=[ close=]', 'open="[" close=', "open='[' close= ", 'open="[" close',
	'open="["close="]"', 'open"["', 'open="[', 'open=["', 'open = "["', 'open="["=', '="["', 'open/', 'open=[/', 'open /', 'open= /', '1="a"',
	'open="" close', 'open="open" close="close"', 'open=[ separators=";"', "open='\"'", 'open="a&b"', 'open\u0080="["', 'open="["\u0085close="]"',
	'a+ close="]"', 'a*+ ', 'a( ', 'a[ ', 'a$', 'attribute="missed" b=', 'attribute missed',
]) {
	math('attributes', `<mfenced ${attr}>${x}${y}</mfenced>`, `<mfenced ${attr}/>${y}`, `<mfenced open="{" ${attr}>${x}</mfenced><mo open=a>+</mo>`);
}
let deep = x;
for (let i = 0; i < 3000; i++) deep = `<mrow>${deep}</mrow>`;
math('depth', deep);

const fixtures = join(repo, 'tests/parity/fixtures');
for (const file of readdirSync(fixtures).filter((name) => name.endsWith('.html')).sort()) {
	const html = readFileSync(join(fixtures, file), 'utf8');
	for (const match of html.matchAll(/<(mml:)?math[\s>][\s\S]*?<\/\1math>/gi)) add('fixture source', match[0]);
	if (!/<(mml:)?math[\s>]/i.test(html)) continue;
	for (const document of [parseHTML(html).document, new JSDOM(html).window.document]) {
		for (const element of document.querySelectorAll('math')) {
			add('fixture serialized', element.outerHTML);
			add('fixture serialized', element.outerHTML.replace(/&amp;nbsp;/g, '&#xA0;').replace(/&nbsp;/g, '&#xA0;'));
		}
	}
}

const lines = cases.map((entry) => JSON.stringify(entry));
writeFileSync(join(repo, 'tests/parity/mathml_cases.json'), `[\n${lines.join(',\n')}\n]\n`);
const counts = {};
for (const { group } of cases) counts[group] = (counts[group] ?? 0) + 1;
console.log(counts, cases.length, 'cases,', cases.filter((entry) => entry.output === null).length, 'throw');
