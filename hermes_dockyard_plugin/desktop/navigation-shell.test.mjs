import {test} from 'node:test';
import assert from 'node:assert/strict';
import {fixtureBrowser} from './browser-harness.mjs';
import {pickProject} from './test-support/project-scope.mjs';

test('searchable project context, requested discard target and retained project routes', async()=>fixtureBrowser(async(page)=>{
 const select=async(id)=>{await page.getByRole('button',{name:'Project context',exact:true}).click(); await page.getByRole('combobox',{name:'Find project'}).fill(id); await page.getByRole('listbox',{name:'Projects'}).getByRole('option',{name:id,exact:true}).click();};
 await select('payments-relaunch');
 await page.locator('[data-tab="project"]').click();
 await page.locator('[data-project-view="overview"].active').waitFor();
 await page.locator('[data-project-view="settings"]').click();
 await page.getByRole('button',{name:/Edit configuration/}).click();
 await page.locator('[data-setting-field="mission"]').fill('Unsaved');
 await select('mobile-client');
 await page.locator('[data-project-switch-confirm]').getByRole('button',{name:'Cancel',exact:true}).click();
 assert.match(await page.getByRole('button',{name:'Project context',exact:true}).innerText(),/payments-relaunch/);
 await select('mobile-client');
 await page.locator('[data-project-switch-confirm]').getByRole('button',{name:'Discard',exact:true}).click();
 await page.locator('[data-project-dashboard="mobile-client"]').waitFor();
 await page.locator('[data-project-view="board"]').click();
 await page.locator('[data-kanban-screen]').waitFor();
 // Design round f: one Vision tab replaced the Objectives and Initiatives
 // tabs and the milestone panel (Sahil 05/10 named it Vision).
 assert.equal(await page.locator('[data-project-view="objectives"], [data-project-view="initiative"]').count(), 0);
 assert.equal((await page.locator('[data-project-view="plan"]').innerText()).trim(), 'Vision');
 await page.locator('[data-project-view="plan"]').click();
 await page.locator('[data-plan-screen="mobile-client"] [data-plan-section="milestone"]').waitFor();
 await page.getByRole('heading',{name:'Vision',exact:true}).waitFor();
}));

test('Leaving unsaved project settings asks first, for another view and for another tab; Cancel keeps them (Quan M1)', async()=>fixtureBrowser(async(page)=>{
 const select=async(id)=>{await page.getByRole('button',{name:'Project context',exact:true}).click(); await page.getByRole('combobox',{name:'Find project'}).fill(id); await page.getByRole('listbox',{name:'Projects'}).getByRole('option',{name:id,exact:true}).click();};
 await select('payments-relaunch');
 await page.locator('[data-tab="project"]').click();
 await page.locator('[data-project-view="settings"]').click();
 await page.getByRole('button',{name:/Edit configuration/}).click();
 const mission=page.locator('[data-setting-field="mission"]');
 await mission.fill('Unsaved library edit');
 // Another view of the same project: this used to drop the edit without a word.
 const leave=page.locator('[data-view-switch-confirm]');
 await page.locator('[data-project-view="workflows"]').click();
 await leave.waitFor();
 assert.match(await leave.innerText(),/settings/i);
 assert.equal(await leave.locator('[data-action="view-switch-save"]').count(),0,'the settings have their own Save');
 await leave.getByRole('button',{name:'Cancel',exact:true}).click();
 assert.equal(await mission.inputValue(),'Unsaved library edit');
 // Another tab.
 const prompt=page.locator('[data-project-switch-confirm]');
 await page.locator('[data-tab="workflows"]').click();
 await prompt.waitFor();
 assert.equal(await prompt.getAttribute('data-nav-target'),'tab:workflows');
 await prompt.getByRole('button',{name:'Cancel',exact:true}).click();
 assert.equal(await prompt.count(),0);
 assert.equal(await mission.inputValue(),'Unsaved library edit');
 // Discard goes, and nothing asks about it again.
 await page.locator('[data-project-view="workflows"]').click();
 await leave.getByRole('button',{name:'Discard',exact:true}).click();
 await page.locator('[data-project-view="workflows"].active').waitFor();
 await page.locator('[data-action="open-workflow-library"]').click();
 await page.locator('[data-action="open-workflow-library"]').waitFor({state:'detached'});
 assert.equal(await prompt.count(),0,'no question about an edit that is already gone');
}));

test('Kanban drag reads back, keyboard alternative and errors never claim success', async()=>fixtureBrowser(async(page,base)=>{
 const errors=[]; page.on('pageerror',e=>errors.push(String(e)));
 await page.getByRole('button',{name:'Project context',exact:true}).waitFor();
 // Sahil 05/10: the app opens on All projects; the board needs a project.
 await pickProject(page,'payments-relaunch');
 const initiallySelected = await page.getByRole('button',{name:'Project context',exact:true}).innerText();
 assert.equal(initiallySelected, 'payments-relaunch');
 await page.locator('[data-tab="notifications"]').click();
 assert.equal(await page.getByRole('button',{name:'Project context',exact:true}).innerText(), initiallySelected);
 await page.locator('[data-tab="project"]').click();
 await page.locator('[data-project-view="board"]').click();
 await page.locator('[data-work-card="HDY-13"]').dragTo(page.locator('[data-board-column="active"]'));
 await page.getByText('Work item moved to in progress.',{exact:true}).waitFor();
 await page.locator('[data-board-column="active"] [data-work-card="HDY-13"]').waitFor();
 // r6: Move lives in the expanded card (the keyboard alternative to dragging).
 await page.locator('[data-card-toggle="HDY-13"]').click();
 await page.getByRole('combobox',{name:'Move HDY-13'}).selectOption('blocked');
 await page.locator('[data-board-column="blocked"] [data-work-card="HDY-13"]').waitFor();
 assert.deepEqual(errors,[]);
}));

// Review of #52: the page kept "Overview" in mind after Settings was opened by
// its own tab, so a work item of the same project opened without asking.
test('A work item of this very project, opened from the header search, asks about unsaved settings too', async()=>fixtureBrowser(async(page)=>{
 // The answer the server's search gives for one of this project's items.
 const item={kind:'work',ref:'HDY-12',title:'Fix double-charge on retry path',project:'payments-relaunch',deep_link:'s2:work/HDY-12'};
 await page.route('**/search?**',(route)=>route.fulfill({json:{results:[item]}}));
 await pickProject(page,'payments-relaunch');
 await page.locator('[data-tab="project"]').click();
 await page.locator('[data-project-view="settings"]').click();
 await page.getByRole('button',{name:/Edit configuration/}).click();
 const mission=page.locator('[data-setting-field="mission"]');
 await mission.fill('Half a thought');
 const open=async()=>{await page.getByRole('searchbox',{name:/Search projects/}).fill('double-charge'); await page.locator('#dockyard-search-results button',{hasText:item.title}).click();};
 const prompt=page.locator('[data-project-switch-confirm]');
 await open();
 await prompt.waitFor();
 await prompt.getByRole('button',{name:'Cancel',exact:true}).click();
 assert.equal(await mission.inputValue(),'Half a thought');
 await open();
 await prompt.getByRole('button',{name:'Discard',exact:true}).click();
 await page.locator('[data-project-view="board"].active').waitFor();
 // Nothing asks again about the edit that is gone.
 await page.keyboard.press('Escape');
 await page.locator('[data-project-view="activity"]').click();
 await page.locator('[data-project-view="activity"].active').waitFor();
 assert.equal(await page.locator('[data-view-switch-confirm]').count(),0);
}));
