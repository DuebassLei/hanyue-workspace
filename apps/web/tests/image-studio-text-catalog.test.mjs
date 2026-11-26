import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { parse, compileScript } from '@vue/compiler-sfc'
import { JSDOM } from 'jsdom'
const dom = new JSDOM('<!doctype html><html><body></body></html>')
for (const key of ['window', 'document', 'Element', 'SVGElement', 'Node']) globalThis[key] = dom.window[key]
dom.window.HTMLDialogElement.prototype.showModal = function () { this.setAttribute('open', '') }
const { createApp, h, nextTick } = await import('vue')
let code = compileScript(parse(readFileSync(new URL('../src/features/image-studio/StudioCatalogPicker.vue', import.meta.url), 'utf8')).descriptor, { id: 'catalog-test', inlineTemplate: true }).content
code = code.replace(/from ['"]vue['"]/g, `from '${import.meta.resolve('vue')}'`)
code = code.replace("import { api, fetchBlobUrl } from '../../api/client'", 'const api = {}; const fetchBlobUrl = () => {}')
code = code.replace("import { createCatalogBrowser } from './catalogBrowser'", 'const createCatalogBrowser = globalThis.__browser')
globalThis.__browser = ({state}) => { Object.assign(state, {items:[],images:{},imageErrors:{},loading:false,error:'',notice:'',offset:0,limit:20,total:0}); return {dispose(){}} }
const Component = (await import(`data:text/javascript;base64,${Buffer.from(code).toString('base64')}`)).default
for (const [kind,label] of [['color','主题色'],['layout','版式']]) test(`${label}文字方案可见并可选择`, async () => {
 const selected=[]; const root=document.createElement('div'); document.body.appendChild(root)
 const item={id:kind,name:`${label}示例`,prompt:'具体文字描述'}
 const app=createApp({render:()=>h(Component,{kind,label,items:[item],onChoose:value=>selected.push(value)})}); app.mount(root); await nextTick()
 const card=document.querySelector('.catalog-card'); assert.ok(card); assert.match(card.querySelector('.text-preview').textContent,/文字方案.*具体文字描述/s); card.click(); assert.deepEqual(selected,[item]); app.unmount(); root.remove()
})
