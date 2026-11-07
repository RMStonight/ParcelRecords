/** Optional isolated Chrome acceptance; no Node dependency is added to the app. */
import assert from 'node:assert/strict';
import { readFile, writeFile, mkdir } from 'node:fs/promises';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { randomBytes } from 'node:crypto';
import { parseArgs } from 'node:util';

const { values } = parseArgs({ options: {
  credentials: { type: 'string' }, uploads: { type: 'string' }, output: { type: 'string' },
  playwright: { type: 'string' }, chrome: { type: 'string' },
} });
for (const key of ['credentials', 'uploads', 'output', 'playwright', 'chrome']) {
  assert(values[key], `Required: --${key}`);
}
const credentials = JSON.parse(await readFile(values.credentials, 'utf8'));
const origin = new URL(credentials.base_url);
assert(['127.0.0.1', 'localhost'].includes(origin.hostname), 'Use an isolated loopback instance.');
assert(credentials.developer.username.startsWith('qa_'), 'Use an isolated QA developer account.');
const { chromium } = await import(pathToFileURL(path.resolve(values.playwright)));
const output = path.resolve(values.output);
await mkdir(output, { recursive: true });
const browser = await chromium.launch({ executablePath: values.chrome, headless: true });
const outcomes = [];
const problems = [];
let completed = false;
const runId = randomBytes(4).toString('hex');
const password = () => randomBytes(20).toString('base64url') + '!9a';
const admin = { username: `qa_admin_${runId}`, password: '1', changed: '2' };
const user = { username: `qa_user_${runId}`, password: '3', changed: '4' };
const adminSuffix = 'A' + runId.slice(0, 3).toUpperCase();
const recordSuffix = 'B' + runId.slice(0, 3).toUpperCase();
const nojsSuffix = 'N' + runId.slice(0, 3).toUpperCase();
credentials.admin = admin;
credentials.user = user;
await writeFile(values.credentials, JSON.stringify(credentials), { mode: 0o600 });
const context = await browser.newContext({ baseURL: origin.origin, viewport: { width: 1440, height: 1000 }, locale: 'zh-CN', timezoneId: 'Asia/Shanghai' });
const page = await context.newPage();
page.on('pageerror', e => problems.push(e.message));
const passed = name => { outcomes.push(name); console.log(`PASS ${name}`); };
async function login(p, account, pass = account.password) {
  await p.goto('/login/');
  await p.locator('[name=username]').fill(account.username);
  await p.locator('[name=password]').fill(pass);
  await p.getByRole('button', { name: '登录', exact: true }).click();
}
async function logout(p) { await p.getByRole('button', { name: '退出', exact: true }).click(); }
async function changePassword(p, account) {
  assert(new URL(p.url()).pathname === '/password/');
  await p.locator('[name=current_password]').fill(account.password);
  await p.locator('[name=new_password]').fill(account.changed);
  await p.locator('[name=password_confirm]').fill(account.changed);
  await p.getByRole('button', { name: '保存密码', exact: true }).click();
  await p.waitForURL(origin.origin + '/');
}
async function createUser(p, account, role) {
  await p.goto('/users/new/');
  await p.locator('[name=username]').fill(account.username);
  await p.locator('[name=display_name]').fill(role === 'admin' ? '验收管理员' : '验收普通用户');
  const roleInput = p.locator('[name=role]');
  if (role === 'admin') await roleInput.selectOption('admin');
  else assert.equal(await roleInput.getAttribute('type'), 'hidden');
  await p.locator('[name=password]').fill(account.password);
  await p.locator('[name=password_confirm]').fill(account.password);
  await p.getByRole('button', { name: '创建用户', exact: true }).click();
  await p.waitForURL('**/users/');
}
async function createRecord(p, tracking, files = [], waybillFiles = []) {
  await p.goto('/records/new/');
  assert.equal(await p.locator('[name=direction]').inputValue(), 'in');
  await p.locator('[name=tracking_no]').fill(tracking);
  await p.locator('[name=carrier]').selectOption('顺丰速运');
  assert.equal(await p.locator('[name=carrier] option').count(), 13);
  assert.equal(await p.locator('[name=contact_name], [name=contact_phone], [name=company]').count(), 0);
  assert.equal(await p.locator('[name=occurred_at], input[type=datetime-local]').count(), 0);
  await p.locator('[name=note]').fill('浏览器验收，合成数据。\n完整备注第二行：' + '请核对运单与包裹照片。'.repeat(12));
  if (files.length) await p.locator('[name=parcel_uploads]').setInputFiles(files.map(f => path.join(values.uploads, f)));
  if (waybillFiles.length) await p.locator('[name=waybill_uploads]').setInputFiles(waybillFiles.map(f => path.join(values.uploads, f)));
  const response = p.waitForResponse(r => r.request().method() === 'POST' && r.url().includes('/records/new/'));
  await p.getByRole('button', { name: '保存记录', exact: true }).click();
  assert.equal((await response).status(), 302);
  await p.waitForURL(/\/records\/[a-f0-9-]+\/$/);
  return new URL(p.url()).pathname;
}
async function layout(p, name, width) {
  await p.setViewportSize({ width, height: 950 });
  const metrics = await p.evaluate(() => ({ width: innerWidth, scroll: document.documentElement.scrollWidth }));
  await p.screenshot({ path: path.join(output, `${name}-${width}.png`), fullPage: true });
  assert(metrics.scroll <= metrics.width + 1, `${name} at ${width}: page overflow ${metrics.scroll}`);
  if (width <= 700 && name === 'list') {
    const sizes = await p.locator('.date-filter input').evaluateAll(inputs => inputs.map(input => ({height: input.getBoundingClientRect().height, padding: getComputedStyle(input).padding})));
    assert.equal(sizes.length, 2);
    assert(sizes.every(size => size.height === 36 && size.padding === '4px 8px'), 'Compact mobile date controls');
  }
}
try {
  await login(page, credentials.developer);
  await page.waitForURL(origin.origin + '/');
  for (const [selector, attribute] of [['link[rel=stylesheet]', 'href'], ['script[src]', 'src']]) {
    const assetURL = new URL(await page.locator(selector).getAttribute(attribute), origin);
    assert(/^[a-f0-9]{16}$/.test(assetURL.searchParams.get('v')), 'Updated assets have a content cache key');
    assert.equal((await context.request.get(assetURL.href)).status(), 200);
  }
  await createUser(page, admin, 'admin');
  passed('developer login and administrator creation');
  await logout(page);
  await login(page, admin);
  await changePassword(page, admin);
  await createUser(page, user, 'user');
  const userRow = page.getByRole('row').filter({ hasText: user.username });
  const resetURL = await userRow.getByRole('link', { name: '重置密码' }).getAttribute('href');
  assert.equal(await page.getByRole('link', { name: '编辑', exact: true }).count(), 0);
  const adminRecord = await createRecord(page, adminSuffix);
  passed('administrator forced password change, ordinary account creation and own record');
  await logout(page);
  await login(page, user);
  await changePassword(page, user);
  const record = await createRecord(page, recordSuffix, ['orientation.jpg', 'transparent.png', 'sample.webp'], ['sample.heic', 'sample.avif']);
  const registeredTime = await page.locator('.detail-grid time').first().getAttribute('datetime');
  assert.equal(await page.getByText('最新编辑时间', {exact: true}).count(), 0);
  const photoLinks = await page.locator('.detail-photos a').evaluateAll(links => links.map(a => a.getAttribute('href')));
  assert.equal(photoLinks.length, 5);
  for (const link of photoLinks) {
    const r = await context.request.get(link);
    assert.equal(r.status(), 200);
    assert.equal(r.headers()['content-type'], 'image/jpeg');
    assert((await r.body()).subarray(0, 2).equals(Buffer.from([255, 216])));
  }
  passed('ordinary login, forced password change, five image formats in two groups and protected photos');
  await layout(page, 'detail', 1440);
  await layout(page, 'detail', 375);
  const fullImageRequests = [];
  page.on('request', request => {
    const url = new URL(request.url());
    if (request.resourceType() === 'image' && url.pathname.startsWith('/photos/') && !url.search) fullImageRequests.push(url.pathname);
  });
  await page.goto('/');
  for (const width of [1440, 701, 700, 390, 375]) await layout(page, 'list', width);
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.evaluate(() => { document.documentElement.style.zoom = '2'; });
  await layout(page, 'list-css-zoom-200', 1440);
  await page.evaluate(() => { document.documentElement.style.zoom = ''; });
  assert.equal(fullImageRequests.length, 0, 'List loads thumbnails only before a preview is opened');
  await page.locator('[name=owner_name]').fill('验收普通');
  await page.getByRole('button', { name: '筛选', exact: true }).click();
  assert.equal(await page.locator('a.record-link').count(), 1);
  assert.equal(await page.locator('a.record-link').getAttribute('href'), record);
  await page.locator('[name=owner_name]').fill(user.username.toUpperCase());
  await page.getByRole('button', { name: '筛选', exact: true }).click();
  assert.equal(await page.locator('a.record-link').count(), 0);
  await page.locator('[name=owner_name]').fill('');
  await page.locator('[name=q]').fill('验收管理员');
  await page.getByRole('button', { name: '筛选', exact: true }).click();
  assert.equal(await page.locator('a.record-link').getAttribute('href'), adminRecord);
  await page.locator('[name=q]').fill(recordSuffix);
  await page.getByRole('button', { name: '筛选', exact: true }).click();
  assert.equal(await page.locator('a.record-link').count(), 1);
  assert(await page.getByText('共 1 条 · 每页最多 25 条').isVisible());
  const listURL = page.url();
  assert.equal(await page.locator('.record-preview, .record-row details, .record-row summary').count(), 0);
  assert.equal(await page.getByText('登录用户名', {exact: true}).count(), 0);
  assert(!(await page.locator('body').innerText()).includes(user.username));
  assert.equal(await page.locator('.record-row .cell-date time').getAttribute('datetime'), registeredTime);
  const previewLink = page.locator('[data-photo-preview]').first();
  await previewLink.click();
  const dialog = page.locator('[data-photo-dialog]');
  await dialog.waitFor({ state: 'visible' });
  await page.waitForFunction(() => document.querySelector('[data-photo-image] img')?.naturalWidth > 0);
  assert.equal(fullImageRequests.length, 1);
  const firstPhoto = await dialog.locator('img').getAttribute('src');
  await dialog.getByRole('button', { name: '下一张', exact: true }).click();
  await page.waitForFunction(() => document.querySelector('[data-photo-image] img')?.naturalWidth > 0);
  assert.notEqual(await dialog.locator('img').getAttribute('src'), firstPhoto);
  await dialog.press('ArrowLeft');
  assert.equal(await dialog.locator('img').getAttribute('src'), firstPhoto);
  await page.screenshot({ path: path.join(output, 'photo-preview-desktop.png') });
  await dialog.press('Escape');
  assert.equal(await dialog.isVisible(), false);
  assert.equal(await previewLink.evaluate(el => el === document.activeElement), true);
  assert.equal(page.url(), listURL);
  await page.setViewportSize({ width: 375, height: 950 });
  await previewLink.click();
  await page.waitForFunction(() => document.querySelector('[data-photo-image] img')?.naturalWidth > 0);
  await layout(page, 'photo-preview', 375);
  await dialog.getByRole('button', { name: '关闭', exact: true }).click();
  assert.equal(page.url(), listURL);
  await page.setViewportSize({ width: 1440, height: 1000 });
  passed('name-only filters, registration time and compact list; private photo preview, navigation, Escape and mobile close');
  const carrierCell = await page.locator('.record-row .cell-carrier').boundingBox();
  // Hit the carrier cell's coordinates: the native stretched anchor receives this click.
  await page.mouse.click(carrierCell.x + carrierCell.width / 2, carrierCell.y + carrierCell.height / 2);
  await page.waitForURL(origin.origin + record);
  await page.goto('/');
  const keyboardLink = page.locator(`a.record-link[href="${record}"]`);
  await keyboardLink.focus();
  await keyboardLink.press('Enter');
  await page.waitForURL(origin.origin + record);
  await page.goto(adminRecord);
  assert.equal(await page.getByRole('link', { name: '编辑', exact: true }).count(), 0);
  assert.equal((await page.goto(adminRecord + 'edit/')).status(), 403);
  passed('responsive lists, search and ordinary cross-owner edit rejection');
  await page.goto(record + 'edit/');
  await layout(page, 'form', 375);
  const stale = await context.newPage();
  await stale.goto(record + 'edit/');
  await page.locator('[name=note]').fill('先保存的版本');
  await page.getByRole('button', { name: '保存记录', exact: true }).click();
  await page.waitForURL(origin.origin + record);
  assert.equal(await page.locator('.detail-grid time').first().getAttribute('datetime'), registeredTime);
  assert(await page.getByText('最新编辑时间', {exact: true}).isVisible());
  await layout(page, 'edited-detail', 375);
  await stale.locator('[name=note]').fill('过期输入应保留');
  const conflict = stale.waitForResponse(r => r.request().method() === 'POST');
  await stale.getByRole('button', { name: '保存记录', exact: true }).click();
  assert.equal((await conflict).status(), 409);
  assert.equal(await stale.locator('[name=note]').inputValue(), '过期输入应保留');
  await layout(stale, 'conflict', 375);
  await stale.close();
  await page.goto(record + 'edit/');
  await page.locator('[name=parcel_uploads]').setInputFiles(path.join(values.uploads, 'fake.jpg'));
  const rejected = page.waitForResponse(r => r.request().method() === 'POST');
  await page.getByRole('button', { name: '保存记录', exact: true }).click();
  assert.equal((await rejected).status(), 400);
  assert(await page.getByText('本次修改尚未保存', { exact: false }).isVisible());
  await page.locator('[name=parcel_uploads]').setInputFiles(Array(6).fill(path.join(values.uploads, 'orientation.jpg')));
  const tooMany = page.waitForResponse(r => r.request().method() === 'POST');
  await page.getByRole('button', { name: '保存记录', exact: true }).click();
  assert.equal((await tooMany).status(), 413);
  assert(await page.getByText('每次最多 5 张', { exact: false }).first().isVisible());
  passed('two browser edit pages return 409; invalid upload preserves fields and explains re-selection');
  // A second real browser session must lose access after an administrator resets its password.
  const oldContext = await browser.newContext({ baseURL: origin.origin });
  const oldPage = await oldContext.newPage();
  await login(oldPage, user, user.changed);
  await oldPage.waitForURL(origin.origin + '/');
  await logout(page);
  await login(page, admin, admin.changed);
  assert.equal((await page.goto(record + 'edit/')).status(), 403);
  await page.goto(resetURL);
  assert(await page.getByText('该用户下次登录需修改密码，已有会话将失效。').isVisible());
  await page.locator('[name=password]').fill(user.password);
  await page.locator('[name=password_confirm]').fill(user.password);
  await page.getByRole('button', { name: '重置密码', exact: true }).click();
  await page.waitForURL('**/users/');
  await oldPage.goto('/');
  assert(new URL(oldPage.url()).pathname === '/login/');
  await oldContext.close();
  passed('administrator cannot edit another record; password reset revokes another browser session');
  await logout(page);
  await login(page, credentials.developer);
  await page.goto('/audit/');
  await layout(page, 'audit', 390);
  await page.goto('/users/');
  await layout(page, 'users', 390);
  // No-JavaScript flows use the same native forms and private image routes.
  const nojs = await browser.newContext({ baseURL: origin.origin, javaScriptEnabled: false, viewport: { width: 375, height: 950 }, timezoneId: 'Asia/Shanghai' });
  const np = await nojs.newPage();
  await login(np, user);
  await changePassword(np, user);
  const nojsRecord = await createRecord(np, nojsSuffix, ['orientation.jpg'], ['sample.heic', 'sample.tiff']);
  const nojsPhoto = await np.locator('.detail-photos a').first().getAttribute('href');
  await np.goto('/');
  const nojsRow = np.locator('.record-row').filter({ has: np.locator(`a[href="${nojsRecord}"]`) });
  assert.equal(await nojsRow.locator('details, summary').count(), 0);
  const popupPromise = np.waitForEvent('popup');
  await nojsRow.locator('[data-photo-preview]').first().click();
  const popup = await popupPromise;
  await popup.waitForLoadState();
  assert(new URL(popup.url()).pathname.startsWith('/photos/'));
  await popup.close();
  assert.equal(new URL(np.url()).pathname, '/');
  const ownerCell = await nojsRow.locator('.cell-owner').boundingBox();
  await np.mouse.click(ownerCell.x + ownerCell.width / 2, ownerCell.y + ownerCell.height / 2);
  await np.waitForURL(origin.origin + nojsRecord);
  await np.goto(nojsRecord + 'edit/');
  await np.locator('[name=note]').fill('关闭 JavaScript 后编辑');
  await np.getByRole('button', { name: '保存记录', exact: true }).click();
  await np.waitForURL(origin.origin + nojsRecord);
  await layout(np, 'nojs-detail', 375);
  await logout(np);
  await login(np, credentials.developer);
  await np.goto(nojsRecord);
  await np.getByRole('button', { name: '删除', exact: true }).click();
  assert(await np.getByRole('heading', { name: '确认删除' }).isVisible());
  await np.getByRole('link', { name: '取消', exact: true }).click();
  assert.equal((await nojs.request.get(nojsRecord)).status(), 200);
  assert(await np.getByRole('link', { name: '编辑', exact: true }).isVisible());
  await np.getByRole('button', { name: '删除', exact: true }).click();
  await np.getByRole('button', { name: '确认删除', exact: true }).click();
  await np.waitForURL(origin.origin + '/');
  assert.equal((await nojs.request.get(nojsPhoto)).status(), 404);
  await np.goto('/?trash=1');
  await np.locator(`a.record-link[href="${nojsRecord}"]`).click();
  await np.getByRole('button', { name: '恢复记录', exact: true }).click();
  await np.waitForURL(origin.origin + nojsRecord);
  assert.equal((await nojs.request.get(nojsPhoto)).status(), 200);
  await logout(np);
  await nojs.close();
  passed('JavaScript disabled: login, password change, upload, edit, cancel deletion, delete, restore and logout');
  credentials.record = record;
  credentials.photo = photoLinks[0];
  credentials.nojs_record = nojsRecord;
  await writeFile(values.credentials, JSON.stringify(credentials), { mode: 0o600 });
  assert.deepEqual(problems, [], 'Browser JavaScript errors');
  completed = true;
} finally {
  await writeFile(path.join(output, 'browser-results.json'), JSON.stringify({ completed, browser: browser.version(), outcomes, problems, real_mobile_device: false, zoom_method: 'CSS zoom:2, not native browser zoom' }, null, 2));
  await browser.close();
}
