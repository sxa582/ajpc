const {test}=require('node:test');
const assert=require('node:assert/strict');
const {links}=require('../assets/sharing.js');
test('sharing composes titles and clean canonical URLs without search-return state',()=>{
  const title='LDL & prevention: α, β and risk';
  const url='https://sxa582.github.io/ajpc/article-PMC1.html?return=private#section';
  const result=links(title,url);
  const mail=new URL(result.email);
  assert.equal(mail.protocol,'mailto:');
  assert.equal(mail.searchParams.get('subject'),title);
  assert.equal(mail.searchParams.get('body'),title+'\r\n\r\nhttps://sxa582.github.io/ajpc/article-PMC1.html');
  const x=new URL(result.x);
  assert.equal(x.origin,'https://x.com');
  assert.equal(x.pathname,'/intent/tweet');
  assert.equal(x.searchParams.get('text'),title);
  assert.equal(x.searchParams.get('url'),'https://sxa582.github.io/ajpc/article-PMC1.html');
  assert.equal(new URL(result.linkedin).searchParams.get('url'),x.searchParams.get('url'));
  assert.ok(!JSON.stringify(result).includes('private'));
});
test('share text cannot inject email headers and long social titles are shortened',()=>{
  const result=links('A\r\nBcc: someone@example.org '+'研究'.repeat(300),'https://example.org/paper.html');
  assert.ok(!new URL(result.email).searchParams.get('subject').includes('\n'));
  assert.equal(new URL(result.email).searchParams.get('bcc'),null);
  assert.ok(new URL(result.x).searchParams.get('text').endsWith('…'));
  for(const url of ['javascript:alert(1)','data:text/plain,test','https://user:password@example.org/paper']) assert.throws(()=>links('Paper',url));
});
