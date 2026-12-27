import {useRef, useState} from 'react'
import * as Dialog from '@radix-ui/react-dialog'
import {CheckCircle, FileJson, Upload, X} from 'lucide-react'
import {backendText, useI18n} from './i18n'
import './strategyImport.css'

type Props={mode:string;account:string;recover:boolean;blocked:boolean;onChoose:()=>Promise<{name?:string;text?:string;noDesktop?:boolean;cancelled?:boolean}>;onClose:()=>void;onImport:(doc:unknown)=>Promise<void>}
const max=16*1024*1024
type Choice={document:unknown;name:string;file:string;count:number|null}

export function StrategyImport({mode,account,recover,blocked,onChoose,onClose,onImport}:Props){
  const {t}=useI18n()
  const [choice,setChoice]=useState<Choice>()
  const [error,setError]=useState('')
  const [manual,setManual]=useState(false)
  const [paste,setPaste]=useState(false)
  const [text,setText]=useState('')
  const [reading,setReading]=useState(false)
  const [drag,setDrag]=useState(false)
  const [busy,setBusy]=useState(false)
  const serial=useRef(0)
  const pending=useRef(false)
  function clear(){
    serial.current++
    setChoice(undefined);setError('');setReading(false);setDrag(false)
  }
  function parse(raw:string,file:string){
    if(new Blob([raw]).size>max){setError(t('app.theStrategyFileCannotExceed'));return}
    try{
      const doc=JSON.parse(raw.replace(/^\uFEFF/,''))
      if(!doc||typeof doc!=='object'||Array.isArray(doc)){setError(t('web.importRootNotObject'));return}
      if('format' in doc&&doc.format!=='raid-boss-strategy'){setError(t('web.importFormat'));return}
      const value=doc.format?doc.strategy:doc
      if(!value||typeof value!=='object'||Array.isArray(value)||!('rules' in value||'objectives' in value||'team' in value)){
        setError(t('web.importNoStrategy'));return
      }
      setChoice({document:doc,file,name:typeof value.name==='string'?value.name:'',count:Array.isArray(value.rules)?value.rules.length:null})
    }catch{setError(t('app.theStrategyFileIsNot'))}
  }
  async function choose(){
    if(busy||reading)return
    clear();setPaste(false);setText('');setReading(true)
    const id=serial.current
    try{
      const picked=await onChoose()
      if(id!==serial.current||picked.cancelled)return
      if(picked.noDesktop){setManual(true);return}
      if(typeof picked.text!=='string'||!picked.name)throw Error(t('import.readFailed'))
      parse(picked.text,picked.name)
    }catch(e){
      if(id===serial.current)setError(backendText(e instanceof Error?e.message:t('import.readFailed')))
    }finally{if(id===serial.current)setReading(false)}
  }
  async function load(files:FileList|null){
    if(busy||!files?.length)return
    clear();setPaste(false);setText('')
    if(files.length!==1){setError(t('import.one'));return}
    const file=files[0],id=serial.current
    if(file.size>max){setError(t('app.theStrategyFileCannotExceed'));return}
    setReading(true)
    try{
      const raw=await file.text()
      if(id===serial.current)parse(raw,file.name)
    }catch{if(id===serial.current)setError(t('import.readFailed'))}
    finally{if(id===serial.current)setReading(false)}
  }
  async function submit(){
    if(!choice||blocked||pending.current||reading)return
    pending.current=true;setBusy(true);setError('')
    try{await onImport(choice.document);onClose()}
    catch(e){setError(backendText(e instanceof Error?e.message:String(e)))}
    finally{pending.current=false;setBusy(false)}
  }
  return <Dialog.Root open onOpenChange={open=>{if(!open&&!pending.current)onClose()}}>
    <Dialog.Portal>
      <Dialog.Overlay className="dialog-overlay"/>
      <Dialog.Content className="dialog-content import-strategy" data-i18n-skip onDragOver={e=>e.preventDefault()}
        onDrop={e=>{e.preventDefault();void load(e.dataTransfer.files)}}>
        <div className="dialog-heading"><div>
          <Dialog.Title>{t(recover?'app.restoreThisModeFromAn':'app.importStrategy')}</Dialog.Title>
          <Dialog.Description>{[mode,account].filter(Boolean).join(' · ')}</Dialog.Description>
        </div><Dialog.Close className="icon-button" disabled={busy} aria-label={t('app.close')}><X size={18}/></Dialog.Close></div>
        <div className="import-tabs">
          <button type="button" aria-pressed={!paste} disabled={busy||reading} onClick={()=>void choose()}><FileJson size={16}/>{t('import.file')}</button>
          <button type="button" aria-pressed={paste} disabled={busy} onClick={()=>{if(!paste){clear();setPaste(true)}}}>{t('import.paste')}</button>
        </div>
        <div className="import-body">
          {!paste?<div className={'import-drop'+(drag?' over':'')} onDragEnter={()=>setDrag(true)} onDragLeave={()=>setDrag(false)}>
            <Upload size={24}/><b>{t('import.drop')}</b>
            {manual?<input type="file" aria-label={t('import.file')} accept=".json,application/json" disabled={busy}
              onChange={e=>{void load(e.currentTarget.files);e.currentTarget.value=''}}/>:<button type="button" className="button primary" disabled={busy||reading} onClick={()=>void choose()}>{t('import.file')}</button>}
            <small>.raid-strategy.json · .json · 16 MiB</small>
          </div>:<>
            <textarea spellCheck={false} autoComplete="off" disabled={busy} placeholder={t('import.pasteHint')}
              aria-label={t('import.paste')} value={text} onChange={e=>{clear();setText(e.target.value)}}/>
            <button type="button" className="button ghost" disabled={busy||!text.trim()} onClick={()=>{clear();parse(text,t('import.paste'))}}>{t('import.check')}</button>
          </>}
          {reading&&<div role="status">{t('import.reading')}</div>}
          {choice&&<div role="status" className="import-summary"><CheckCircle size={17}/><div><strong>{choice.name||choice.file}</strong>
            <small>{choice.name?choice.file:''} {choice.count!=null&&t('app.ruleCount',{count:choice.count})}</small></div></div>}
          {error&&<p role="alert">{error}</p>}
        </div>
        <div className="dialog-footer"><span>{t(recover?'import.recoveryHint':'import.hint')}</span><div>
          <Dialog.Close className="button ghost" disabled={busy}>{t('app.cancel')}</Dialog.Close>
          <button type="button" className="button primary" disabled={!choice||blocked||reading||busy} onClick={()=>void submit()}>
            {t(busy?'import.busy':recover?'import.restore':'import.confirm')}</button></div></div>
      </Dialog.Content>
    </Dialog.Portal>
  </Dialog.Root>
}
