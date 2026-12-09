"""Browser smoke test against an isolated, seeded development database.

Required environment: QA_ADMIN_USERNAME, QA_EMPLOYER_USERNAME, QA_PASSWORD.
Never run uploads against production. Screenshots are written to QA_OUTPUT.
"""
import os
import sys
from uuid import uuid4
from pathlib import Path

from playwright.sync_api import sync_playwright, expect


def run(base_url):
    output = Path(os.environ.get('QA_OUTPUT', '/tmp/zhasco-browser-results'))
    output.mkdir(parents=True, exist_ok=True)
    password = os.environ['QA_PASSWORD']
    marker = uuid4().hex[:8]
    filename = f'guarantee-{marker}.pdf'
    note = f'تضمین انجام تعهدات — آزمون مرورگر {marker}'
    with sync_playwright() as playwright:
        options = {'headless': True}
        if os.environ.get('QA_CHROMIUM'):
            options['executable_path'] = os.environ['QA_CHROMIUM']
        browser = playwright.chromium.launch(**options)
        context = browser.new_context(viewport={'width': 1280, 'height': 900}, accept_downloads=True)
        page = context.new_page()
        errors = []
        page.on('pageerror', lambda error: errors.append(f'{page.url}: {error.stack}'))
        page.on('response', lambda response: errors.append(f'{response.status} {response.url}') if response.status >= 400 else None)
        page.goto(base_url + '/admin/login/')
        page.locator('#id_username').fill(os.environ['QA_ADMIN_USERNAME'])
        page.locator('#id_password').fill(password)
        page.locator('button[type=submit], input[type=submit]').first.click()
        page.wait_for_url('**/admin/')
        page.goto(base_url + '/admin/portal/document/add/')
        expect(page.get_by_role('button', name='ثبت و نمایش به کارفرما')).to_be_visible()
        page.locator('#id_employer').select_option(index=1)
        expect(page.locator('#id_project option')).to_have_count(2)
        page.locator('#id_project').select_option(index=1)
        page.locator('#id_category').select_option('guarantee')
        page.locator('#id_notes').fill(note)
        page.locator('#id_upload').set_input_files({'name': filename, 'mimeType': 'application/pdf', 'buffer': b'%PDF-1.4 browser test'})
        page.screenshot(path=str(output / 'admin-desktop.png'), full_page=True)
        page.get_by_role('button', name='ثبت و نمایش به کارفرما').click()
        page.wait_for_url('**/admin/portal/document/')
        expect(page.get_by_text('سند ثبت شد و در پنل کارفرما قابل مشاهده است.')).to_be_visible()
        page.goto(base_url + '/admin/portal/document/add/')
        page.set_viewport_size({'width': 375, 'height': 812})
        assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'), 'Admin horizontal overflow'
        page.screenshot(path=str(output / 'admin-mobile.png'), full_page=True)
        context.clear_cookies()
        for width, height in [(1280, 900), (375, 812)]:
            page.set_viewport_size({'width': width, 'height': height})
            page.goto(base_url + '/portal/login/')
            page.screenshot(path=str(output / f'login-{width}.png'), full_page=True)
            assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'), 'Login horizontal overflow'
        page.locator('#id_username').fill(os.environ['QA_EMPLOYER_USERNAME'])
        page.locator('#id_password').fill(password)
        page.get_by_role('button', name='ورود به پنل').click()
        page.wait_for_url('**/portal/')
        for width, height in [(1280, 900), (375, 812)]:
            page.set_viewport_size({'width': width, 'height': height})
            page.screenshot(path=str(output / f'projects-{width}.png'), full_page=True)
            assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'), 'Projects horizontal overflow'
        page.get_by_role('link', name='مشاهده اسناد').first.click()
        for width, height in [(1280, 900), (375, 812)]:
            page.set_viewport_size({'width': width, 'height': height})
            expect(page.get_by_text(note)).to_be_visible()
            assert page.locator('input[name=from], input[name=to]').count() == 0
            assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'), 'Documents horizontal overflow'
            page.screenshot(path=str(output / f'documents-{width}.png'), full_page=True)
        page.locator('#document-query').fill(marker)
        page.locator('#document-category').select_option('guarantee')
        page.get_by_role('button', name='جست‌وجو', exact=True).click()
        expect(page.locator('.portal-document')).to_have_count(1)
        with page.expect_download() as downloaded:
            page.get_by_role('link', name=f'دانلود {filename}', exact=True).click()
        assert Path(downloaded.value.path()).read_bytes() == b'%PDF-1.4 browser test'
        page.locator('.portal-document h3 a').click()
        expect(page.get_by_role('heading', name='فایل‌های سند')).to_be_visible()
        page.locator('h1').evaluate("element => element.textContent = 'a'.repeat(190) + '.pdf'")
        assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'), 'Long filename horizontal overflow'
        assert page.locator('.portal-back').bounding_box()['height'] >= 44, 'Small back touch target'
        assert page.get_by_role('link', name='پروژه‌های من', exact=True).bounding_box()['height'] >= 44, 'Small navigation touch target'
        assert not errors, errors
        browser.close()
    print('Browser smoke passed: upload, publication, customer login, category filtering, download, desktop and mobile layouts.')


if __name__ == '__main__':
    run(sys.argv[1] if len(sys.argv) > 1 else 'http://127.0.0.1:8765')
