"""Smoke checks for the offline UI. Requires playwright and a Chromium executable.
Loads HTML into a blank page (no network). Does not test localStorage in this opaque origin.
"""
import hashlib,json,os
from pathlib import Path
from playwright.sync_api import sync_playwright
p=Path(__file__).resolve().parents[1]/'ui'/'step-studio.html'
with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH','/usr/bin/chromium'),args=['--no-sandbox'])
    page=browser.new_page(viewport={'width':1440,'height':1100})
    errors=[];page.on('pageerror',lambda err:errors.append(str(err)))
    page.set_content(p.read_text());assert page.locator('#validation').inner_text()=='Checks pass'
    page.locator('#run').click();page.wait_for_function("document.querySelector('#runStatus').textContent==='SUCCEEDED'")
    output=json.loads(page.locator('#result').inner_text());md=page.locator('#artifact').text_content()
    assert output['outputs']['specification']['checksum']=='sha256:'+hashlib.sha256(md.encode()).hexdigest()
    if os.getenv('PREVIEW_PATH'):page.screenshot(path=os.environ['PREVIEW_PATH'],full_page=True)
    page.locator('[data-kind=script]').click();page.locator('#run').click();assert page.locator('#runStatus').inner_text()=='SUCCEEDED'
    page.locator('[data-kind=gate]').click();page.locator('#run').click();assert 'REJECTED' in page.locator('#result').inner_text()
    page.locator('#scenario').select_option('missing');page.locator('#run').click();assert page.locator('#runStatus').inner_text()=='FAILED'
    page.locator('#scenario').select_option('heartbeat');page.locator('#run').click();[page.locator('#tick').click() for _ in range(3)];assert page.locator('#runStatus').inner_text()=='RETRY_WAIT';page.locator('#retry').click();page.locator('#finish').click();assert page.locator('#runStatus').inner_text()=='SUCCEEDED'
    page.locator('[data-kind=human]').click();page.locator('#scenario').select_option('normal');page.locator('#run').click();assert page.locator('#runStatus').inner_text()=='WAITING';page.locator('#reject').click();assert page.locator('#runStatus').inner_text()=='SUCCEEDED';assert 'REJECTED' in page.locator('#result').inner_text()
    page.locator('[data-tab=Ports]').click();assert 'Input ports' in page.locator('#fields').inner_text()
    page.locator('[data-tab=Identity]').click();page.locator('[data-path="metadata/name"]').fill('Custom Approval');page.locator('[data-path="metadata/name"]').press('Tab');assert page.locator('#cellName').inner_text()=='Custom Approval'
    assert not errors,errors
    print('PASS: 4 strategies, Markdown SHA-256, missing output, expiry/retry, human wait/reject, edit/diagram. No page errors.')
    browser.close()
