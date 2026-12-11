const assert=require('node:assert/strict');
const {spawn}=require('node:child_process');const {once}=require('node:events');const path=require('node:path');const fs=require('node:fs');const readline=require('node:readline');const {chromium}=require('playwright');
async function main(){
 const fixture=spawn(process.argv[2],['-B',path.join(__dirname,'qa_beta_browser.py'),'--emitir-convite-ficticio','--email-qa'],{stdio:['pipe','pipe','inherit']});
 const output=readline.createInterface({input:fixture.stdout});let browser;
 try{
  const [line]=await Promise.race([once(output,'line'),once(fixture,'exit').then(code=>{throw Error('Fixture saiu '+code);})]);const {qa_url,invite}=JSON.parse(line);
  browser=await chromium.launch({channel:'msedge',headless:true});const width=process.argv.includes('--mobile')?390:1200;const page=await browser.newPage({viewport:{width,height:850}});page.setDefaultTimeout(30000);
  const errors=[];page.on('pageerror',e=>errors.push(e.message));
  const releaseNotice=page.locator('#release-notice[open]');
  await page.addLocatorHandler(releaseNotice,()=>releaseNotice.getByRole('button',{name:'Fechar novidades'}).click());
  const folder=process.env.TERAKRON_QA_SCREENSHOTS || path.join(__dirname,'qa-visual-10030');fs.mkdirSync(folder,{recursive:true});
  async function shot(name){await page.screenshot({path:path.join(folder,name+'-'+width+'.png'),fullPage:true});}
  async function mailbox(){return (await page.request.get(qa_url+'/__qa__/email')).json();}
  async function logout(){
    await page.locator('#menu-open').click();
    await page.locator('[data-menu-action="logout"]').click();
  }
  async function login(user,password){await page.locator('#alias').fill(user);await page.locator('#password').fill(password);await page.locator('#access-submit').click();await page.locator('#workspace').waitFor();}
  await page.goto(qa_url);await page.locator('#access-title').filter({hasText:'Acesse sua conta'}).waitFor();assert.equal(await page.locator('#notice').isVisible(),false);assert.match(await page.locator('#access').innerText(),/Organize\. Proteja\. Cresça\./);await shot('login');
  await page.locator('#access-mode').click();
  const legacyInvite=process.argv.includes('--convite');
  await page.locator('#alias').fill(legacyInvite?'qa-recorrencia':'cadastro-publico');
  await page.locator('#registration-email').fill('novo-browser@terakron.com.br');
  if(legacyInvite){
    await page.locator('#invite-field summary').click();
    await page.locator('#invite').fill(invite);
  }else{
    assert.equal(await page.locator('#invite').isVisible(),false);
  }
  await page.locator('#invite-consent').check();assert.equal(await page.locator('#password').isVisible(),false);await shot('cadastro');
  await page.locator('#access-submit').click();await page.locator('#signup-code').waitFor();assert.equal((await mailbox()).length,1);assert.equal(await page.locator('#workspace').isVisible(),false);assert.match(await page.locator('#access-help').innerText(),/novo-browser@terakron.com.br/);
  const code=(await mailbox())[0].code;await page.locator('#signup-code').fill(code==='000000'?'111111':'000000');await page.locator('#access-submit').click();await page.locator('#access-form .form-error').waitFor();await shot('codigo-email');
  await page.locator('#signup-code').fill(code);await page.locator('#access-submit').click();await page.locator('#access-title').filter({hasText:'Crie sua senha'}).waitFor();await page.locator('#password').fill('Abcde123!');await page.locator('#access-confirmation').fill('Outra123!');await page.locator('#access-submit').click();await page.locator('#access-form .form-error').filter({hasText:'iguais'}).waitFor();
  await page.locator('#access-confirmation').fill('Abcde123!');await page.locator('#access-show-password').click();assert.equal(await page.locator('#password').getAttribute('type'),'text');await page.locator('#access-show-password').click();await shot('criar-senha');await page.locator('#access-submit').click();await page.locator('#status').filter({hasText:'Cadastro concluído'}).waitFor();assert.equal(await page.locator('#alias').inputValue(),'novo-browser@terakron.com.br');await login('novo-browser@terakron.com.br','Abcde123!');await page.locator('#email-completion-banner').waitFor({state:'hidden'});
  await page.reload();await page.locator('#workspace').waitFor();await logout();await login('qa-recuperacao','001236');await page.locator('#email-completion-banner').waitFor();assert.equal(await page.locator('#menu-open').isVisible(),true);
  await page.locator('#complete-email').click();const profile=page.locator('#profile-dialog');await profile.locator('[name=email]').fill('legado-browser@terakron.com.br');await profile.locator('#profile-email-form [name=password]').fill('001236');await profile.locator('#profile-email-form .primary').click();const legacyCode=(await mailbox()).at(-1).code;await profile.locator('#profile-code-form [name=code]').fill(legacyCode);await profile.locator('#profile-code-form .primary').click();await page.locator('#profile-email-status').filter({hasText:'E-mail confirmado:'}).waitFor();
  const before=(await mailbox()).length;await profile.locator('#profile-email-form [name=password]').fill('001236');await profile.locator('#profile-email-form .primary').click();await page.locator('#profile-email-status').filter({hasText:'Nenhuma alteração'}).waitFor();assert.equal((await mailbox()).length,before);await page.getByRole('button',{name:'Fechar meu cadastro',exact:true}).click();await logout();
  await page.locator('#access-operator-recovery').click();await page.locator('#access-help-dialog').waitFor();assert.match(await page.locator('#access-help-dialog').innerText(),/suporte@terakron.com.br/);await shot('ajuda');await page.locator('#access-help-close').click();
  await page.locator('#access-recovery').click();await page.locator('#alias').fill('legado-browser@terakron.com.br');await page.locator('#access-submit').click();await page.locator('#access-title').filter({hasText:'Recupere sua senha'}).waitFor();const temporary=(await mailbox()).at(-1).temporary_password;assert.equal(temporary.length,36);await shot('recuperar');
  await page.locator('#password').fill(temporary);await page.locator('#access-submit').click();await page.locator('#recovery-password-dialog').waitFor();const reset=page.locator('#recovery-password-form');await reset.locator('[name=password]').fill('NovaSenha123!');await reset.locator('[name=confirmation]').fill('NovaSenha123!');await shot('nova-senha');await reset.locator('.primary').click();await page.locator('#recovery-password-dialog').waitFor({state:'hidden'});await login('legado-browser@terakron.com.br','NovaSenha123!');
  assert.deepEqual(errors,[]);assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),true);
  console.log('APROVADO: Edge'+width+'px, entrada direta,cadastro por código antes de senha,F5,legado sem bloqueio,confirmação única,ajuda,temporária e redefinição. Sem erroJS ou rolagem horizontal. Dados/e-mails simulados.');
 }finally{if(browser)await browser.close();output.close();fixture.stdin.end();}
}
main().catch(e=>{console.error(e.stack||e);process.exitCode=1;});
