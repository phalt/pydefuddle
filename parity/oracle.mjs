// Runs upstream Defuddle for the Python tests. Reads one JSON request per line on stdin and
// writes one JSON response per line on stdout. Requests:
//   {"op": "markdown", "html"}                  convert HTML to Markdown
//   {"op": "parse", "html", "url", "options", "responses"}
//        run the whole pipeline. `responses` is a list of {"match", "status", "body", "url"}: a request
//        gets the first response whose `match` is in its URL or body. Other requests fail. The result has
//        the `requests` that upstream made.
//   {"op": "function", "module", "fn", "args"}  call one exported function
//   {"op": "date", "text"}                      parse a date as new Date(text) does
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
const cannedFetch = (responses, requests) => async (input, init = {}) => {
	const url = String(input);
	const headers = Object.fromEntries(new Headers(init.headers));
	requests.push({ url, method: init.method ?? 'GET', headers, body: init.body ?? null });
	const found = responses.find(({ match }) => url.includes(match) || String(init.body ?? '').includes(match));
	if (!found) throw new Error('the oracle has no network access');
	const response = new Response(found.body, { status: found.status ?? 200 });
	Object.defineProperty(response, 'url', { value: found.url ?? url });
	return response;
};

const operations = {
	markdown: ({ html }) => createMarkdownContent(html, ''),
	parse: async ({ html, url, options, responses = [] }) => {
		const requests = [];
		const fetch = cannedFetch(responses, requests);
		const result = await Defuddle(parse(html, url), url, { separateMarkdown: true, fetch, ...options });
		return { ...result, requests };
	},
	function: ({ module, fn, args }) => load(module)[fn](...args) ?? null,
	date: ({ text }) => {
		const date = new Date(text);
		return isNaN(date) ? null : date.toISOString();
	},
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
