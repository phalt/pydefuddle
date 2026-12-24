// Writes tests/parity/temml_cases.json: LaTeX inputs with the MathML that temml renders.
import { readFileSync, readdirSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const repo = join(here, '..');
const temml = (await import(pathToFileURL(join(here, 'node_modules/temml/dist/temml.mjs')).href)).default;
const tables = JSON.parse(readFileSync(join(repo, 'pydefuddle/data/temml_tables.json'), 'utf8'));

const cases = [];
const seen = new Set();
function add(group, input, displayMode) {
	const key = `${displayMode ? 'D' : 'T'}${input}`;
	if (seen.has(key)) return;
	seen.add(key);
	let output = null;
	try {
		output = temml.renderToString(input, { displayMode, throwOnError: false });
	} catch {
		// null records that temml throws something other than a ParseError.
	}
	cases.push({ group, input, display: displayMode, output });
}
const both = (group, ...inputs) => {
	for (const input of inputs) {
		add(group, input, false);
		add(group, input, true);
	}
};

// Every symbol of both modes, alone and inside a group.
for (const mode of ['math', 'text']) {
	for (const name of Object.keys(tables.symbols[mode])) {
		add(`symbol ${mode}`, mode === 'math' ? name : `\\text{${name}}`, false);
		add(`symbol ${mode}`, mode === 'math' ? `x_{${name}}^{${name}}` : `\\textbf{${name}}`, true);
	}
}

// Every function, called with the arguments its definition asks for, and with none.
const argFor = (type, optional) => {
	const body = { size: '1pt', raw: 'red', url: 'https://example.com/a.png', hbox: 'ab' }[type] ?? 'x';
	return optional ? `[${body}]` : `{${body}}`;
};
for (const [name, spec] of Object.entries(tables.functions)) {
	let call = name;
	for (let i = 0; i < (spec.numOptionalArgs || 0); i++) call += argFor(spec.argTypes?.[i], true);
	for (let i = 0; i < (spec.numArgs || 0); i++) {
		call += argFor(spec.argTypes?.[i + (spec.numOptionalArgs || 0)], false);
	}
	both(`function ${spec.type}`, call);
	both(`function ${spec.type}`, name, `${name} ${name}`, `x${call}y`);
	if (spec.numArgs > 0) both(`function ${spec.type}`, `${name}{`, `${name}{}`);
}
both('function verb', '\\verb|a b|', '\\verb*|a b|', '\\verb', '\\verb|a', '\\verb+a+');

// Every macro, with as many arguments as its body uses.
for (const [name, body] of Object.entries(tables.macros)) {
	let numArgs = 0;
	const stripped = body.replace(/##/g, '');
	while (stripped.includes(`#${numArgs + 1}`)) numArgs += 1;
	both('macro', name + '{x}'.repeat(numArgs));
	if (numArgs > 0) both('macro', name);
}
for (const name of tables.macroFunctions) both('macro function', `${name}{x}{y}`, name);
both('macro function', '\\char65', '\\char"41', "\\char'101", '\\char', '\\char65x');
both('macro function', '\\dots', 'a\\dots b', '\\dots+', '\\cdots', '\\dotsc', '\\dotso', '\\dotsb', '\\dotsi', '\\dotsm');
both('macro function', '\\TextOrMath{a}{b}', '\\expandafter\\relax\\relax', '\\noexpand\\alpha');
both('macro function', '\\Set{x|x>0}', '\\Braket{a|b}', '\\set{x}', '\\pdv{f}{x}', '\\pdv[2]{f}{x}');

// Every environment, with a body of one, two and four cells.
const bodies = ['x', 'a&b', 'a\\\\b', 'a&b\\\\c&d', '', 'a\\\\', '&', 'a&b&c'];
for (const name of Object.keys(tables.environments)) {
	const arg = tables.environments[name].numArgs > 0 ? '{c}' : '';
	for (const body of bodies) both(`environment ${name}`, `\\begin{${name}}${arg}${body}\\end{${name}}`);
	both(`environment ${name}`, `\\begin{${name}}${arg}x`, `\\begin{${name}}${arg}x\\end{array}`);
}
both('environment', '\\begin{array}{|c:l|}a&b\\\\c&d\\end{array}', '\\begin{array}{}x\\end{array}');
both('environment', '\\begin{array}{|}x\\end{array}', '\\begin{array}{z}x\\end{array}');
both('environment', '\\begin{array}{cc}\\hline a&b\\\\\\hline\\hline c&d\\\\\\hdashline\\end{array}');
both('environment', '\\begin{matrix*}[l]a&b\\end{matrix*}', '\\begin{matrix*}[z]a\\end{matrix*}');
both('environment', '\\begin{align}a&=b\\tag{1}\\\\c&=d\\notag\\end{align}');
both('environment', '\\begin{align}a&=b\\label{eq}\\end{align}', '\\begin{align}a\\label{x}\\label{y}\\end{align}');
both('environment', '\\begin{alignat}{1}a&=b\\end{alignat}', '\\begin{alignat}{z}a\\end{alignat}');
both('environment', '\\begin{alignat}{2}a&=b&c&=d\\end{alignat}', '\\begin{alignedat}{2}a&=b\\end{alignedat}');
both('environment', '\\begin{CD}A @>f>> B\\\\@VgVV @VVhV\\\\C @= D\\end{CD}', '\\begin{CD}A @. B\\end{CD}');
both('environment', '\\begin{CD}A @>>> \\end{CD}', '\\begin{CD}A @z B\\end{CD}', '\\begin{CD}A @>f B\\end{CD}');
both('environment', '\\begin{CD}A @|B\\end{CD}', '\\begin{CD}@AaAA\\end{CD}', '\\begin{CD}A@>a@>B\\end{CD}');
both('environment', '\\bordermatrix{&1&2\\cr a&b&c\\cr}', '\\bordermatrix[\\{\\}]{&1\\cr a&b\\cr}');
both('environment', '\\bordermatrix{}', '\\matrix{a&b\\cr c&d\\cr}', '\\bordermatrix[(]{&1\\cr a&b\\cr}');
both('environment', '\\begin{subarray}{cc}a\\end{subarray}', '\\begin{subarray}{c}a&b\\end{subarray}');
both('environment', '\\begin{array}{c}\\begin{array}{c}a\\end{array}\\end{array}');
both('environment', '\\begin{equation}\\begin{split}a&=b\\\\&=c\\end{split}\\end{equation}');
both('environment', '\\begin{gather}\\begin{aligned}a\\end{aligned}\\end{gather}');
both('environment', '\\begin{array}{c}x\\arraystretch\\end{array}', '\\def\\arraystretch{1.5}\\begin{array}{c}x\\end{array}');
both('environment', '\\def\\arraystretch{z}\\begin{array}{c}x\\end{array}', '\\def\\arraycolsep{2pt}\\begin{array}{c}x\\end{array}');
both('environment', '\\def\\arraycolsep{z}\\begin{array}{c}x\\end{array}', '\\def\\arraystretch{1}\\begin{matrix}a\\end{matrix}');

// Structures that combine the builders.
both('supsub', 'x^2', 'x_2', 'x^2_3', 'x_3^2', 'x^{2^3}', '{x^2}^3', 'x^{}', 'x_{}', '^2', '_2', 'x^', 'x_');
both('supsub', '\\sum_{i=1}^n', '\\int_0^1', '\\lim_{x\\to0}', '\\max_x', '\\sum\\limits_a^b', '\\int\\nolimits_a');
both('supsub', '\\operatorname*{lim}_x', '\\operatorname{sin}^2 x', '\\sideset{_a^b}{_c^d}\\sum');
both('supsub', '\\prescript{a}{b}{C}', '\\sideset{}{_c}\\sum', '\\sideset{_a}{}\\sum', '\\sideset{a}{b}\\sum');
for (const letter of ['A', 'B', 'D', 'J', 'd', 'f', 'l', 'x', 'Δ', 'α', 'Π', '2', '+']) {
	both('supsub pad', `${letter}^2`, `${letter}_2^2`);
}
both('frac', '\\frac{1}{2}', '\\dfrac12', '\\tfrac12', '\\cfrac12', '\\binom12', '\\dbinom12', '\\tbinom12');
both('frac', '1\\over2', '1\\choose2', '1\\atop2', '1\\brace2', '1\\brack2', '1\\above1pt2', '1\\above0pt2');
both('frac', '\\genfrac(){1pt}{0}{a}{b}', '\\genfrac{}{}{}{}{a}{b}', '\\genfrac(){0pt}{3}{a}{b}');
both('frac', '\\genfrac(){1pt}{z}{a}{b}', '\\genfrac[]{2px}{1}{a}{b}', '\\frac{\\frac{\\frac{a}{b}}{c}}{d}');
both('frac', '\\sfrac{12}{34}', '\\sfrac{a}{2}', '\\sfrac{1}{b}', '\\sfrac{}{}');
both('delim', '\\left(x\\right)', '\\left.x\\right.', '\\left<x\\right>', '\\left\\lbrace x\\right\\rbrace');
both('delim', '\\left(\\middle|x\\right)', '\\left(\\middle/x\\right)', '\\middle|', '\\left(x', 'x\\right)');
both('delim', '(x)', '[x]', '\\{x\\}', '\\langle x\\rangle', '\\lVert x\\rVert', '\\llbracket x\\rrbracket');
both('delim', '(x', ')x(', '\\lfloor x', '\\big(', '\\Bigl[', '\\biggr)', '\\Biggm|', '\\big', '\\big x', '\\bigl^2');
both('delim', '\\left\\{\\begin{matrix}a\\end{matrix}\\right\\}', '(\\frac{a}{b})', '\\left(\\textcolor{red}{x}\\right)');
both('color', '\\textcolor{red}{x}', '\\color{red}x', '\\textcolor{#ff0000}{x}', '\\textcolor{ff0000}{x}');
both('color', '\\textcolor[HTML]{ff0000}{x}', '\\textcolor[RGB]{255,0,0}{x}', '\\textcolor[rgb]{1,0,0}{x}');
both('color', '\\textcolor[HTML]{zz}{x}', '\\textcolor[RGB]{1,2}{x}', '\\textcolor[rgb]{2,0,0}{x}');
both('color', '\\definecolor{a}{HTML}{ff0000}\\textcolor{a}{x}', '\\definecolor{1}{HTML}{ff0000}');
both('color', '\\definecolor{a}{zz}{ff0000}', '\\textcolor{notacolor}{x}', '\\textcolor{Apricot}{x}');
both('color', '\\colorbox{red}{x}', '\\fcolorbox{red}{blue}{x}', '\\fcolorbox[HTML]{ff0000}{00ff00}{x}', '\\color{red}');
both('spacing', 'a\\,b', 'a\\;b', 'a\\!b', 'a\\quad b', 'a\\qquad b', 'a\\ b', 'a~b', 'a\\thinspace b');
both('spacing', '\\kern1em', '\\kern-1em', '\\kern0em', '\\mkern18mu', '\\hskip1pt', '\\mskip1mu', '\\kern1zz');
both('spacing', '\\kern{1em}', '\\kern1', '\\kern.5em', '\\kern 1 em', '\\kern+1em', '\\kern1px', '\\kern1mu');
both('units', '\\rule{1em}{2pt}', '\\rule[3pt]{1em}{2pt}', '\\rule[-3pt]{1em}{2pt}', '\\rule{0pt}{0pt}');
for (const unit of Object.keys(tables.ptPerUnit)) both('units', `\\kern1${unit}`, `\\rule{1${unit}}{1${unit}}`);
both('accent', '\\hat{x}', '\\widehat{abc}', '\\tilde{x}', '\\widetilde{abc}', '\\vec{x}', '\\bar{x}', '\\dot{x}');
both('accent', "\\'a", '\\"a', '\\`a', '\\^a', '\\~a', '\\=a', '\\.a', '\\u a', '\\v a', '\\H a', '\\r a', '\\c a');
both('accent', '\\hat x', '\\hat{}', '\\hat', '\\widehat{\\frac{a}{b}}', '\\overline{\\overline{x}}');
both('accent', '\\overbrace{abc}^x', '\\underbrace{abc}_y', '\\overbracket{ab}', '\\underbracket{ab}');
both('accent', '\\underleftarrow{ab}', '\\utilde{ab}', '\\undergroup{ab}', '\\underparen{ab}');
both('arrow', '\\xrightarrow{abc}', '\\xleftarrow[a]{b}', '\\xrightarrow{}', '\\xrightarrow[]{}', '\\xmapsto{a}');
both('arrow', '\\xtofrom{a}', '\\xrightleftharpoons{a}', '\\xlongequal{a}', '\\xRightarrow{a}');
both('font', '\\mathrm{abc}', '\\mathit{abc}', '\\mathrm{a1b}', '\\mathit{a1}', '\\mathrm{}', '\\mathrm{x}');
both('font', '\\mathbb{R}', '\\mathcal{X}', '\\mathfrak{X}', '\\mathscr{X}', '\\mathsf{X}', '\\mathtt{X}');
both('font', '\\boldsymbol{x}', '\\boldsymbol{+}', '\\boldsymbol{\\frac ab}', '\\bm{x}', '\\Bbb{R}', '\\frak{X}');
both('font', '{\\rm abc}', '{\\bf x}{\\it y}', '\\mathnormal{x}', '\\up@greek{\\alpha}', '\\mathsfit{x}');
both('text', '\\text{hello world}', '\\text{a  b}', '\\text{}', '\\textbf{b}', '\\textit{i}', '\\textsc{sc}');
both('text', '\\emph{e}', '\\emph{\\emph{e}}', '\\textrm{r}', '\\textsf{s}', '\\texttt{t}', '\\textmd{m}', '\\textup{u}');
both('text', '\\text{$x^2$}', '\\text{\\(x\\)}', '\\text{a\\\\b}', '\\text{\\{\\}}', '\\text{~}', '\\text{\\%}');
both('style', '\\displaystyle x', '\\textstyle x', '\\scriptstyle x', '\\scriptscriptstyle x');
both('style', '{\\displaystyle a}{b}', '\\frac{\\displaystyle a}{b}', '\\scriptscriptstyle\\frac ab');
both('size', '\\tiny x', '\\Huge x', '\\normalsize x', '\\small\\frac ab', '\\large{\\tiny x}');
both('misc', '\\phantom{x}', '\\hphantom{x}', '\\vphantom{x}', '\\smash{x}', '\\smash[t]{x}', '\\smash[b]{x}');
both('misc', '\\smash[tb]{x}', '\\smash[z]{x}', '\\mathllap{x}', '\\mathrlap{\\frac ab}', '\\mathclap{x}');
both('misc', '\\rlap{x}', '\\llap{x}', '\\clap{x}', '\\raisebox{2pt}{x}', '\\raise2pt\\hbox{x}', '\\lower2pt\\hbox{x}');
both('misc', '\\vcenter{x}', '\\reflectbox{x}', '\\pmb{x}', '\\hbox{x}', '\\mathchoice{a}{b}{c}{d}');
both('misc', '\\frac{\\mathchoice abcd}{\\mathchoice abcd}', '\\not=', '\\not\\in', '\\not\\frac ab', '\\not x');
both('misc', '\\boxed{x}', '\\fbox{x}', '\\cancel{x}', '\\bcancel{x}', '\\xcancel{x}', '\\sout{x}', '\\angl{x}');
both('misc', '\\cancelto{0}{x}', '\\cancelto{0}{f}', '\\cancelto{0}{\\sum}', '\\cancelto{0}{abc}', '\\longdiv{x}');
both('misc', '\\phase{x}', '\\textcircled{a}', '\\overline{x}', '\\underline{x}', '\\includegraphics{a.png}');
both('misc', '\\includegraphics[width=1em,height=2em,alt=a]{b.png}', '\\includegraphics[totalheight=3em]{a.png}');
both('misc', '\\includegraphics[width=z]{a.png}', '\\includegraphics[bogus=1]{a.png}', '\\includegraphics{}');
both('misc', '\\class{a}{x}', '\\id{a}{x}', '\\style{color:red}{x}', '\\data{a=1}{x}', '\\data{a}{x}');
both('tag', '\\tag{A}x', '\\tag*{A}x', '\\tag{A}', 'x\\tag{A}', '\\tag{A}\\tag{B}x', '\\begin{equation}\\tag{A}x\\end{equation}');
both('label', '\\label{eq1}', '\\label{}', '\\label{a b!}', '\\ref{eq1}', '\\eqref{eq1}', '\\ref{}');
both('def', '\\def\\foo{bar}\\foo', '\\def\\foo#1{[#1]}\\foo x', '\\def\\foo#1#2{#2#1}\\foo ab');
both('def', '\\gdef\\foo{a}\\foo', '\\edef\\foo{\\alpha}\\foo', '\\xdef\\foo{a}\\foo', '\\def\\foo{\\foo}\\foo');
both('def', '\\def#1{a}', '\\def\\foo#2{a}', '\\def\\foo#1', '\\def\\foo', '\\def\\foo{a', '\\long\\def\\foo{a}\\foo');
both('def', '\\global\\def\\foo{a}\\foo', '\\global x', '\\let\\a=\\alpha \\a', '\\let\\a\\alpha \\a', '\\let\\a=x\\a');
both('def', '\\let\\a=\\undefinedcmd \\a', '\\futurelet\\a\\relax x', '\\let{a}', '\\futurelet\\a');
both('def', '\\newcommand{\\x}{y}\\x', '\\newcommand\\x{y}\\x', '\\newcommand{\\x}[1]{#1}\\x a');
both('def', '\\newcommand{\\frac}{y}', '\\renewcommand{\\frac}{y}\\frac', '\\renewcommand{\\zzz}{y}');
both('def', '\\providecommand{\\x}{y}\\x', '\\providecommand{\\frac}{y}\\frac12', '\\newcommand{\\x}[a]{y}');
both('def', '\\newcommand{\\x}[1{y}', '\\newcommand{x}{y}', '\\def\\arraystretch{2}\\begin{matrix}a\\end{matrix}');
both('mode', '$x$', '\\(x\\)', '\\)', '\\]', '\\text{$x$}', '\\text{\\(x\\)}', '\\text{$x}', 'x$', '$');
both('break', 'a\\\\b', 'a\\\\[2pt]b', 'a\\\\ b', 'a\\cr b', 'a\\newline b', 'a\\\\*b');
both('linebreak', 'a+b=c', 'a\\ltr b', '\\begin{array}{c}a\\\\b\\end{array}');

// Malformed input, whose error output reaches the reader.
const malformed = [
	'', ' ', '{', '}', '{}', '{x', 'x}', '{{x}', '\\', '\\\\', '#', '#1', '&', '_', '^', '~', '%', '%x',
	'a%b\nc', '\\undefinedcommand', '\\undefinedcommand{x}', '\\frac', '\\frac{1}', '\\sqrt[', '\\sqrt[]{x}',
	'\\begin', '\\begin{', '\\begin{}', '\\end{matrix}', '\\begin{matrix}x\\end{pmatrix}', '\\begin{zz}x\\end{zz}',
	'\\begin{matrix}', '\\hline', '\\hdashline', '\\cr', '\\@char{a}', '\\@char{}', '\\@char{1114112}',
	'\\@char{-1}', '\\relax', '\\relax\\relax', '\\mathop', '\\limits', 'x\\limits', '\\nolimits',
	'\\left', '\\right', '\\middle', '\\left(\\right', '\\left1x\\right2', '\\bigl{x}', '\\over', 'a\\over',
	'\\tag', '\\label', '\\ref', '\\text', '\\verb', '\\operatorname', '\\operatorname*', '\\sideset{a}{b}',
	'\\prescript', '\\mathchoice{a}{b}{c}', '\\genfrac', '\\rule{1em}', '\\kern', '\\includegraphics',
	'\\color', '\\textcolor{red}', '\\definecolor{a}{HTML}', '\\class{a}', '\\mathtip{a}{b}', '\\toggle{a}',
	'\\ce{H2O}', '\\pu{123 kJ}', '\\\\atopfrac', '\\\\abovefrac{a}{1pt}{b}', '\\\\globallong', '\\\\globallet',
	'\\\\globalfuture', '\\env@tag{x}', '\\env@notag', '\\pres@cript{a}{b}{c}', '\\@ifnextchar a{b}{c}',
	'\\@ifstar{a}{b}', '\\@firstoftwo{a}{b}', '\\@secondoftwo{a}{b}', '\\operatorname@{x}', '\\up@greek{x}',
	'x'.repeat(2000), '{'.repeat(200) + 'x' + '}'.repeat(200), '\\frac{'.repeat(60) + 'x' + '}{y}'.repeat(60),
	'\\def\\a{\\a}\\a', '\\def\\a{\\b}\\def\\b{\\a}\\a', 'ß', '\u0000', '\u00a0', '\u2009', '\ud83d\ude00',
	'\u00e9', 'e\u0301', '\\text{\ud83d\ude00}', '\\text{\u0000}', '\\mathrm{\ud835\udc00}', '\ud835\udc00',
	'\\unicode{65}', '\\symbol{65}', '\\makeatletter', '\\par', '\\hbox', '\\vbox{x}', '\\halign{x}',
];
for (const input of malformed) both('malformed', input);

// mhchem: \ce and \pu, which the dist bundle defines.
const chem = [
	'H2O', 'Sb2O3', 'H+', 'CrO4^2-', 'AgCl2^-', '[AgCl2]-', 'Y^99+', 'Y^{99+}', '2 H2O', '0.5 H2O',
	'1/2 H2O', '(1/2) H2O', '$n$ H2O', '$x$ Na(NH4)HPO4', 'KCr(SO4)2.12 H2O', 'A*B', 'A.B',
	'^{227}_{90}Th+', '^{0}_{-1}n^{-}', '^227_90Th+', '^{2}_{3}X^{4}_{5}', 'A^n', 'A_n',
	'H2O(aq)', 'NaOH(aq,$\\infty$)', 'Fe(s)', 'CO2(g)', 'NaCl(aq, sat)', 'X($o$)', 'X(\\ca$c$)',
	'CO2 + C -> 2 CO', 'Hg^2+ ->[I-] HgI2 ->[I-] [Hg^{II}I4]^2-', 'A <-> B', 'A <--> B', 'A <=> B',
	'A <=>> B', 'A <<=> B', 'A -> B', 'A <- B', 'A ->[x] B', 'A ->[x][y] B', 'A ->[\\text{cat}] B',
	'A ->C[x] B', 'A ->T[x] B', 'A ->M[x] B', 'A ->[$x$] B', 'A2 + B2 <=>[+ 2OH-][+ 2H+] 2 AB',
	'A + B', 'A - B', 'A = B', 'A < B', 'A > B', 'A << B', 'A >> B', 'A \\pm B', 'A +- B', 'A +/- B',
	'A \\approx B', 'A $\\approx$ B', 'NaOH v', 'NaOH ^', 'NaOH (v)', 'NaOH (^)',
	'A\\bond{-}B', 'A\\bond{1}B', 'A\\bond{=}B', 'A\\bond{2}B', 'A\\bond{#}B', 'A\\bond{3}B',
	'A\\bond{~}B', 'A\\bond{~-}B', 'A\\bond{~=}B', 'A\\bond{~--}B', 'A\\bond{-~-}B', 'A\\bond{...}B',
	'A\\bond{....}B', 'A\\bond{->}B', 'A\\bond{<-}B', 'A\\bond{<}B', 'A\\bond{>}B', 'A\\bond{??}B',
	'C6H5-CHO', 'A-B-C', 'A=B', 'A#B', 'A...B', 'A-C+', '1s2 2s2 2p6', '2sp3', 'sp-orbital',
	'Fe^{II}Fe^{III}2O4', 'Fe^{+II}', 'Fe^{-II}', 'Fe^{\\pm 0}', 'Fe^{$\\pm$ 0}', 'Mn^{+VII}O4-',
	'OCO^{2-}', 'NO2^{-}', 'moles', 'pH', 'pOH', 'iPr', 'iBu', 'pKa', '\\mu-Cl',
	'\\alpha-Glucose', '\\beta-D-Glucose', 'A, B', 'A,B', 'A; B', 'H2O, HCl', '{A}{B}',
	'\\frac{1}{2}', '\\frac{a}{b} H2O', '\\overset{x}{y}', '\\underset{x}{y}', '\\underbrace{A}_{B}',
	'\\color{red}{A}', '\\color{red} A', '\\color#FF0000{A}', '\\ce{H2O}', '\\text{text}',
	'$\\mathrm{x}$', '${x}$', '\\!', '\\,', '\\;', '\\:', '\\ ', 'A\\, B', 'A~B', 'A|B', 'A/B',
	'A \\\\ B', 'A & B', '\\hline', 'X... Y', '...', 'A \\ca B', '\\ca A', 'a-b', 'x-', '-x',
	'e-', 'OH-', 'H3O+', 'SO4^2-', 'Ca^2+', 'Zn^2+ + 2 e- -> Zn', '$a$', '$-$', '$2n-1$',
	'A_{(aq)}', 'A_{(s)}', 'X_{y}', 'X_{1/2}', 'X_{a,b}', 'X_{\\text{a}}', 'X_{$a$}',
	'1000', '12345', '123456789', '1,5', '1.5', '-1,5', '.5', 'A{}B', 'A{B}C', '{}', '{',
	'\\unknownmacro', '\\unknownmacro{x}', 'H2O\\text{}', 'H2O ', ' H2O', 'H2O  HCl', '\\\\',
];
for (const input of chem) {
	both('mhchem ce', `\\ce{${input}}`);
	add('mhchem ce arg', `\\ce ${input}`, false);
}
const units = [
	'123 kJ', '123 kJ//mol', '123 kJ/mol', '123 kJ mol-1', '123 kJ.mol-1', '123 kJ*mol-1',
	'1.2e3 J', '1.2E3 J', '1.2 x 10^3 J', '1.2 \\times 10^3 J', '1.2 * 10^3 J', '1.2e-3 J',
	'1.2e{-3} J', '1,2e3 J', '45 \\pm 2 kg', '45 +- 2 kg', '45 +/- 2 kg', '+45 kg', '-45 kg',
	'1234567 m', '12345 m', '1234 m', '123,456 m', '1.234567 m', '0.5 m', '(1.5) m',
	'100 \u00b0C', '100 ^oC', '100 ^{o}C', '100 \u00b0F', '100 ^oF', '100 ^{o}F', '5 K', 'm s^{-1}',
	'5^3 m', '5^{3} m', '2^-3 J', '{5} m', 'm/s', 'm//s', 'J/(mol K)', 'kg m2 s-2', '1 mmHg',
	'123', '', ' ', '%', '\\%', '\\permil', '1 {\\mu}m', '$x$ m', 'x m', '1 \\mu s',
];
for (const input of units) {
	both('mhchem pu', `\\pu{${input}}`);
	add('mhchem pu arg', `\\pu ${input}`, false);
}
// Every bond, arrow and operator of texify, and inputs that reach its other branches.
for (const bond of ['-', '1', '=', '2', '#', '3', '~', '~-', '~=', '~--', '-~-', '...', '....', '->', '<-', '<', '>']) {
	both('mhchem bond', `\\ce{A\\bond{${bond}}B}`);
}
for (const arrow of ['->', '\u2192', '\u27f6', '<-', '<->', '<-->', '<=>', '\u21cc', '<=>>', '<<=>']) {
	both('mhchem arrow', `\\ce{A ${arrow} B}`, `\\ce{A ${arrow}[a][b] B}`);
}
for (const text of ['\\ce', '\\pu', '\\ce{', '\\pu{', '\\ce{}', '\\pu{}', '\\ce{{}', '\\ce{}}', '\\ce }',
	'\\ce{\\ce{H2O}}', '\\ce{\\pu{1 m}}', '\\pu{\\ce{H2O}}', '\\ce{$}', '\\ce{$$}', '\\ce{^}', '\\ce{_}',
	'\\ce{^^}', '\\ce{_1}', '\\ce{\\bond}', '\\ce{\\bond{}}', '\\ce{\\color}', '\\ce{\\color{}}',
	'\\ce{\\frac}', '\\ce{\\frac{a}}', '\\ce{\\overset{a}}', '\\ce{->[}', '\\ce{A ->[a}', '\\ce{[}',
	'\\ce{]}', '\\ce{(}', '\\ce{)}', '\\ce{\\{}', '\\ce{\\}}', '\\pu{+}', '\\pu{-}', '\\pu{//}',
	'\\pu{/}', '\\pu{^}', '\\pu{{}}', '\\ce{\\text}', '\\ce{\\mathrm}']) {
	both('mhchem malformed', text);
}

// LaTeX taken from the parity fixtures.
const decode = (text) =>
	text
		.replace(/&lt;/g, '<')
		.replace(/&gt;/g, '>')
		.replace(/&quot;/g, '"')
		.replace(/&#39;/g, "'")
		.replace(/&apos;/g, "'")
		.replace(/&nbsp;/g, '\u00a0')
		.replace(/&amp;/g, '&');
const fixtures = join(repo, 'tests/parity/fixtures');
for (const name of readdirSync(fixtures).sort()) {
	if (!name.endsWith('.html')) continue;
	const html = readFileSync(join(fixtures, name), 'utf8');
	const found = new Set();
	for (const match of html.matchAll(/data-latex="([^"]*)"/g)) found.add(decode(match[1]));
	for (const match of html.matchAll(/encoding="application\/x-tex">([^<]*)</g)) found.add(decode(match[1]));
	for (const match of html.matchAll(/type="math\/tex[^"]*">([^<]*)</g)) found.add(decode(match[1]));
	for (const latex of found) {
		if (latex.trim() === '') continue;
		both('fixture', latex);
	}
}

const lines = cases.map((item) => JSON.stringify(item)).join(',\n');
writeFileSync(join(repo, 'tests/parity/temml_cases.json'), `[\n${lines}\n]\n`);
const groups = new Map();
for (const item of cases) groups.set(item.group.split(' ')[0], (groups.get(item.group.split(' ')[0]) ?? 0) + 1);
console.log(`${cases.length} cases`);
for (const [group, count] of [...groups].sort()) console.log(`  ${group}: ${count}`);
