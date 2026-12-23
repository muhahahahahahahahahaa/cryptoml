// Smoke test the embedded dashboard selectors and charts with a lightweight DOM.
const fs=require('fs'),vm=require('vm'),assert=require('assert')
const html=fs.readFileSync(process.argv[2],'utf8')
const elements={},selects=[]
class Element{
  constructor(){this.value='';this.innerHTML=''}
  append(...args){}
  replaceChildren(...opts){this.opts=opts;this.value=opts[0]?.value}
  insertAdjacentHTML(_,text){this.innerHTML+=text}
}
const document={querySelector:key=>elements[key]??=new Element(),
 createElement:key=>{let el=new Element();if(key==='select')selects.push(el);return el}}
class Option{constructor(text,value){this.value=value}}
const script=html.split('<script>')[1].split('</script>')[0]
const context={document,Option,Blob,Response,atob,DecompressionStream}
vm.runInNewContext(script,context).then(()=>{
 const check=()=>{assert(elements.main.innerHTML.includes('Fold stability'),elements.section.textContent);assert(!/undefined|NaN/.test(elements.main.innerHTML))}
 check()
 for(const el of selects){el.value=el.opts.at(-1).value;el.onchange();check()}
 console.log('Offline selectors passed:',selects.length)
})
