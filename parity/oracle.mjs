// Runs upstream Defuddle for the Python tests. Reads one JSON request per line on stdin and
// writes one JSON response per line on stdout. Requests:
//   {"op": "markdown", "html"}                  convert HTML to Markdown
//   {"op": "parse", "html", "url", "options"}   run the whole pipeline
//   {"op": "call", "module", "fn", "html", "args", "options"}
//        call one exported function on a parsed page and return the page body
import { createRequire } from 'node:module';
import { dirname, join } from 'node:path';
import { createInterface } from 'node:readline';
import { JSDOM, VirtualConsole } from 'jsdom';

const require = createRequire(import.meta.url);
const dist = dirname(require.resolve('defuddle'));
const load = path => require(join(dist, path));
const { createMarkdownContent } = load('markdown.js');
const { Defuddle } = await import('defuddle/node');

// Upstream logs to the console. Stdout carries the protocol, so keep it clean.
let logged = [];
console.log = console.warn = console.error = (...args) => logged.push(args.map(String).join(' '));

const parse = (html, url) =>
	new JSDOM(html, { url: url || 'https://example.com/', virtualConsole: new VirtualConsole() }).window.document;
const offline = () => Promise.reject(new Error('the oracle has no network access'));

const operations = {
	markdown: ({ html }) => createMarkdownContent(html, ''),
	parse: ({ html, url, options }) =>
		Defuddle(parse(html, url), url, { separateMarkdown: true, fetch: offline, ...options }),
	call: ({ module, fn, html, url, args = [] }) => {
		const doc = parse(html, url);
		const value = load(module)[fn](...args.map(a => (a === '$body' ? doc.body : a === '$doc' ? doc : a)));
		return { body: doc.body.innerHTML, value: value === undefined || value?.nodeType ? null : value };
	},
};

for await (const line of createInterface({ input: process.stdin })) {
	logged = [];
	let response;
	try {
		const request = JSON.parse(line);
		response = { result: await operations[request.op](request) };
	} catch (error) {
		response = { error: String(error?.stack ?? error) };
	}
	process.stdout.write(JSON.stringify({ ...response, logged }) + '\n');
}
