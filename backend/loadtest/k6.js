// k6 load test: the same checks as loadtest/locustfile.py, for k6 users.
//
//   k6 run backend/loadtest/k6.js                                  # localhost:8000
//   BASE_URL=https://<staging-api> k6 run backend/loadtest/k6.js
//   PROFILE_ID=<id> PROFILE_TOKEN=<token> BASE_URL=https://<staging-api> \
//     k6 run backend/loadtest/k6.js
//
// PRODUCTION GUARD: a non-localhost BASE_URL is refused unless it clearly
// looks like staging, and known production hosts are refused unless BOTH
// ALLOW_PROD_LOADTEST=1 and I_UNDERSTAND_THIS_HITS_PRODUCTION=1 are set.
// Load-testing the live free-plan API spends its limits, wakes it, and can
// send alert email; use a staging copy (DEPLOY.md) instead.
import http from 'k6/http';
import { check, fail, sleep } from 'k6';

const BASE_URL = (__ENV.BASE_URL || 'http://localhost:8000').replace(/\/$/, '');
const PROFILE_ID = __ENV.PROFILE_ID || '';
const PROFILE_TOKEN = __ENV.PROFILE_TOKEN || '';
const VUS = Number(__ENV.VUS || 20);

function guardProduction() {
  let host;
  try {
    host = new URL(BASE_URL).hostname.toLowerCase();
  } catch (e) {
    fail(`BASE_URL is not a valid URL: ${BASE_URL}`);
  }
  const local = host === 'localhost' || host === '127.0.0.1' || host === '::1';
  const stagingLike = /(^|[.-])(staging|stage|dev|test|preview)([.-]|$)/.test(host);
  const prodLike =
    host.endsWith('.onrender.com') ||
    host.endsWith('.pages.dev') ||
    host.endsWith('.workers.dev') ||
    host.endsWith('.vercel.app') ||
    /(^|[.-])(prod|production|live)([.-]|$)/.test(host);
  const override =
    __ENV.ALLOW_PROD_LOADTEST === '1' &&
    __ENV.I_UNDERSTAND_THIS_HITS_PRODUCTION === '1';
  if (!local && prodLike && !override) {
    fail(
      `Refusing to load-test production-looking host ${host}. ` +
        'Use staging, or set ALLOW_PROD_LOADTEST=1 and ' +
        'I_UNDERSTAND_THIS_HITS_PRODUCTION=1 if you really mean it.'
    );
  }
  if (!local && !stagingLike && !override) {
    fail(
      `Refusing non-local host ${host}: it does not look like staging. ` +
        'Name staging hosts with staging/dev/test, or use the two ' +
        'ALLOW_PROD_LOADTEST override variables deliberately.'
    );
  }
}

guardProduction();

export const options = {
  stages: [
    { duration: '30s', target: Math.max(1, Math.floor(VUS / 4)) },
    { duration: '2m', target: VUS },
    { duration: '30s', target: 0 },
  ],
  thresholds: {
    // Design target: p95 under 500 ms (same as the Locust script).
    http_req_duration: ['p(95)<500'],
    http_req_failed: ['rate<0.01'],
    checks: ['rate>0.99'],
  },
};

export default function () {
  const health = http.get(`${BASE_URL}/healthz`, { tags: { name: '/healthz' } });
  check(health, { 'healthz 200': (r) => r.status === 200 });

  const jobs = http.get(`${BASE_URL}/jobs?limit=50`, { tags: { name: '/jobs' } });
  check(jobs, { 'jobs 200': (r) => r.status === 200 });

  const stats = http.get(`${BASE_URL}/stats`, { tags: { name: '/stats' } });
  check(stats, { 'stats 200': (r) => r.status === 200 });

  if (PROFILE_ID && PROFILE_TOKEN) {
    const match = http.get(`${BASE_URL}/match/${PROFILE_ID}`, {
      headers: { 'X-Profile-Token': PROFILE_TOKEN },
      tags: { name: '/match/{id}' },
    });
    check(match, { 'match 200': (r) => r.status === 200 });
  }
  sleep(1 + Math.random() * 4); // a person reading a page between clicks
}
