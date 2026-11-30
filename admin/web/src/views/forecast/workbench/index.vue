<script setup>
import { computed, onMounted, onBeforeUnmount, reactive, ref, shallowRef, watch } from 'vue'
import { useUserStore } from '@/store'
import { openArchive } from './uploadArchive'
import AppPage from '@/components/page/AppPage.vue'
import { getToken } from '@/utils'
import benchmark from '@studio/../experiments/语言模型基准汇总.csv?raw'
import ForecastReport from './ForecastReport.vue'

defineOptions({ name: '预测工作台' })
const models = [
  {label: 'GPT 6.2 Astra', value: 'astral'}, {label: 'DeepSeek V4.1 Flash', value: 'deepseek'},
  {label: 'GLM 5.4', value: 'glm'}, {label: '手动配置 · 本地规则分析', value: 'local'},
]
const demo = {time_col:'日期', need_sort:false, granularity:'1D', id_col:null, target_cols:['销量甲'], past_covariates:[], known_future_covariates:['活动','星期'], prediction_length:7, cleaning_ops:[]}
const pretty = value => JSON.stringify(value, null, 2)
const file = shallowRef(null), profile = shallowRef(null), result = shallowRef(null)
const step = ref(1), selected = ref([])
const indexes = computed(() => (profile.value?.columns ?? []).flatMap((c,i) => selected.value.includes(c) ? [i] : []))
function selectColumns(values) {
  selected.value=profile.value.columns.filter(c=>values.includes(c)); clearPlan(); result.value=null; notice.value=''
}
const model = ref('astral'), demand = ref(''), expanded = ref([]), series = ref(0)
const blank = () => ({time_col:null,id_col:[],target_cols:[],past_covariates:[],known_future_covariates:[],granularity:'1D',prediction_length:28,need_sort:true,cleaning_ops:[]})
const plan = ref(blank())
const defaults=()=>({start:'',end:'',order:'asc',amount:28,unit:'D',interval:null})
const scope=reactive(defaults()), checked=ref(null), ambiguous=ref(false)
const units={s:'秒',min:'分钟',H:'小时',D:'天',W:'周',steps:'步'}
watch(()=>[plan.value.time_col,...plan.value.id_col,scope.start,scope.end],()=>{scope.interval=null;ambiguous.value=false},{flush:'sync'})
watch([plan,scope],()=>{checked.value=null},{deep:true,flush:'sync'})
const formatTime=t=>t?.replace('T',' ').replace(/ 00:00:00$/, '')
function checkScope(next=false) {return perform('核对范围',async()=>{
  const info=await(await request('profile',form({task:task.value,scope:JSON.stringify(scope)}))).json()
  if(info.needs_interval){ambiguous.value=true;notice.value='组内时间间隔证据不足或不一致，请确认间隔后重试。';return}
  plan.value.granularity=info.granularity;plan.value.prediction_length=info.prediction_length; checked.value=info
  if(next)step.value=3
})}
function clearPlan() { plan.value=blank(); Object.assign(scope,defaults()); checked.value=null; ambiguous.value=false; expanded.value=[] }
function applyPlan(data) {
  const {scope:parsedScope,...fields}=structuredClone(data)
  plan.value={...fields,id_col:Array.isArray(data.id_col)?[...data.id_col]:data.id_col?[data.id_col]:[]}
  Object.assign(scope,parsedScope??{...defaults(),amount:data.prediction_length})
  ambiguous.value=!!scope.interval
  settings.prediction_length=null
}
const roles=['time_col','id_col','target_cols','past_covariates','known_future_covariates']
function choices(role) {
  const taken=roles.filter(r=>r!==role).flatMap(r=>plan.value[r]??[])
  return selected.value.map(value=>({label:value,value,disabled:taken.includes(value)}))
}
const featureCols=computed(()=>[...plan.value.past_covariates,...plan.value.known_future_covariates])
function setFeatures(cols) {
  plan.value.known_future_covariates=plan.value.known_future_covariates.filter(c=>cols.includes(c))
  plan.value.past_covariates=cols.filter(c=>!plan.value.known_future_covariates.includes(c))
}
function featureType(col,known) {
  for(const key of ['past_covariates','known_future_covariates']) plan.value[key]=plan.value[key].filter(c=>c!==col)
  plan.value[known?'known_future_covariates':'past_covariates'].push(col)
}
const frequencies={'1min':'每分钟','5min':'每 5 分钟','15min':'每 15 分钟','1H':'每小时','1D':'每天','1W':'每周'}
const frequencyOptions=computed(()=> [...new Set([...Object.keys(frequencies),plan.value.granularity])].map(value=>({value,label:frequencies[value]??value})))
const ready=computed(()=>!!plan.value.time_col && plan.value.target_cols.length>0 && Number.isSafeInteger(scope.amount) && scope.amount>0)
const task=computed(()=>{const t=plan.value,valid=[...t.target_cols,...featureCols.value];return pretty({...t,id_col:t.id_col.length>1?t.id_col:t.id_col[0]??null,cleaning_ops:t.cleaning_ops.filter(op=>valid.includes(op.column))})})
const operation = ref(''), notice = ref(''), error = ref(false)
const settings = reactive({batch_size:64, context_length:null, prediction_length:null, inference_mode:'direct', cross_learning:false})
const quantiles = ref('0.1, 0.5, 0.8, 0.9')
const groups = computed(() => result.value?.analysis.rows ?? [])
const group = computed(() => groups.value[series.value])
const seriesOptions = computed(() => groups.value.map((g,i) => ({label:`${g.series} · ${g.target}`, value:i})))
const summary = computed(() => result.value ? {模型:result.value.model, 参数:result.value.settings, 清洗:result.value.cleaning, 数据画像:profile.value?.profile} : profile.value?.profile)
const stages = [['数据接入与结构校验','上传文件 / 预览画像与前后行'],['自然语言与任务拆解','识别粒度 / 特征 / 清洗规则'],['Chronos-2 调参与运行','设置窗口步长 / 执行预测'],['预测曲线、报告与导出','可视化图表 / 事实核验 / Excel']]
const history = ref([]), panel = ref('')
function reset() {
  selected.value=[]; file.value=null; profile.value=null; result.value=null; step.value=1; demand.value=''; clearPlan(); notice.value=''; model.value='astral'; expanded.value=[]; series.value=0
  Object.assign(settings,{batch_size:64,context_length:null,prediction_length:null,inference_mode:'direct',cross_learning:false}); quantiles.value='0.1, 0.5, 0.8, 0.9'
}
const controller = new AbortController()
onBeforeUnmount(() => controller.abort())
async function request(name, body, json = false) {
  const headers = {token:getToken()}
  if (json) headers['Content-Type'] = 'application/json'
  const response = await fetch(`${import.meta.env.VITE_BASE_API}/forecast/${name}`, {
    method:body ? 'POST' : 'GET', body, headers, signal:controller.signal,
  })
  if (!response.ok) {
    const details = await response.json().catch(() => ({}))
    const message = details.detail ?? details.msg ?? `请求失败（HTTP ${response.status}）`
    throw new Error(typeof message === 'string' ? message : pretty(message))
  }
  return response
}
async function perform(name, fn) {
  if (operation.value) return
  operation.value = name; notice.value = ''; error.value = false
  try { await fn() } catch (e) { error.value = true; notice.value = e.message }
  finally { operation.value = '' }
}
function form(fields={}) {
  const body = new FormData(); body.append('file', file.value)
  if (profile.value) body.append('selected_columns',JSON.stringify(selected.value))
  for (const [key,value] of Object.entries(fields)) body.append(key,value)
  return body
}
async function loadFile(upload, example=false) {
  step.value=1; demand.value=''; file.value=upload; profile.value=null; result.value=null; clearPlan(); expanded.value=[]
  profile.value = await (await request('profile',form())).json()
  selected.value=[...profile.value.columns]
  if (example) {
    applyPlan(demo); demand.value='预测销量甲未来七天，参考已排好的活动和星期。'; model.value='local'
  }
  notice.value='请核对文件和样例，确认后进入下一步。'
}
const uploads=ref([]), archiveWarning=ref(''), user=useUserStore()
let store
async function refreshUploads() { uploads.value=(await store.list()).sort((a,b)=>b.at-a.at) }
onMounted(async()=>{try {store=await openArchive(user.userId); await refreshUploads()} catch {archiveWarning.value='本浏览器无法读取上传历史。'}})
onBeforeUnmount(()=>store?.close())
function upload({file: entry}) { return perform('上传', async()=>{
  await loadFile(entry.file)
  try {await store.save(entry.file,profile.value.profile.rows); await refreshUploads(); archiveWarning.value=''}
  catch {archiveWarning.value='当前文件可继续预测，但未能保存历史副本。请检查浏览器存储空间。'}
}) }
function reuseUpload(id) {return perform('载入历史文件',async()=>{const saved=await store.file(id);if(!saved)throw new Error('历史副本不存在');await loadFile(saved)})}
function deleteUpload(id) {return perform('删除历史副本',async()=>{await store.remove(id);await refreshUploads();notice.value='已删除历史副本，不影响当前任务或原文件。'})}
function loadExample() { return perform('示例', async () => {
  const blob=await (await request('example')).blob(); await loadFile(new File([blob],'日销量与排期.xlsx'),true)
}) }
function parse() { return perform('解析', async () => {
  applyPlan(await (await request('parse',form({demand:demand.value,provider:model.value,business:'true'}))).json())
  notice.value='解析完成。请核对字段用途，下面每项都可以修改。'

}) }
function predict() { return perform('预测', async () => {
  JSON.parse(task.value)
  const params = {...settings,quantile_levels:quantiles.value.split(',').map(Number)}
  result.value = null
  result.value = await (await request('predict', form({report_only:'true',demand:demand.value,scope:JSON.stringify(scope),task:task.value,settings:JSON.stringify(params),provider:model.value}))).json()
  step.value=4; history.value.unshift({name:file.value.name,count:result.value.count,time:new Date().toLocaleTimeString()}); series.value=0; notice.value=`${result.value.successful_groups?'预测完成':'全部分组历史不足，未运行模型'}：成功 ${result.value.successful_groups} 组，跳过 ${result.value.skipped_count} 组，共 ${result.value.count} 条预测。`
}) }
function download() { return perform('导出', async () => {
  const blob=await (await request('export',JSON.stringify({report:result.value.report}),true)).blob()
  const url=URL.createObjectURL(blob), link=document.createElement('a'); link.href=url; link.download='预测明细与分析报告.xlsx'; document.body.append(link);link.click();link.remove()
  setTimeout(() => URL.revokeObjectURL(url),1000); notice.value='预测结果已导出。'
}) }
</script>

<template>
  <AppPage>
    <header class="top"><h2>一站式智能预测工作台</h2><n-space align="center"><n-tag round size="small">{{ profile ? file.name : '未加载数据' }}</n-tag><n-tag round size="small" type="info">{{ models.find(m=>m.value===model)?.label }}</n-tag><n-button size="small" @click="panel='history'">历史记录（{{ history.length }}）</n-button><n-button size="small" @click="panel='bench'">评测基准速查</n-button><n-button size="small" :disabled="!!operation" @click="reset">重新开始</n-button></n-space></header>
    <n-modal :show="!!panel" preset="card" style="width:min(780px,95vw)" :title="panel==='history'?'本页运行记录':'语言模型基准 · 12 个用例'" @update:show="panel=''">
      <template v-if="panel==='history'"><p v-if="!history.length">尚无运行记录</p><p v-for="(h,i) in history" :key="i">{{ h.time }} · {{ h.name }} · {{ h.count }} 条预测</p></template><div v-else class="sample"><table><tbody><tr v-for="line in benchmark.trim().split('\n')" :key="line"><td v-for="(v,i) in line.split(',')" :key="i">{{ v }}</td></tr></tbody></table></div>
    </n-modal>
    <main class="surface"><nav aria-label="预测流程"><button v-for="([title,desc],i) in stages" :key="title" :class="{active:i+1===step}" :disabled="i+1>=step || !!operation" @click="step=i+1; notice='' "><b>{{ i+1 }}</b><span>第 {{ i+1 }} 步：{{ title }}<small>{{ desc }}</small></span></button></nav>
    <div v-if="step === 1" class="workspace"><n-card title="选择或上传待预测数据表" size="small">
          <n-form-item label="数据表">
            <n-space vertical>
              <n-space align="center">
                <n-upload :default-upload="false" :show-file-list="false" accept=".csv,.xlsx" :disabled="!!operation" @change="upload"><n-button>上传数据表</n-button></n-upload>
                <n-button text type="primary" :disabled="!!operation" @click="loadExample">载入示例</n-button>
              </n-space>
              <n-text depth="3">{{ file ? file.name + (profile ? ` · ${profile.profile.rows} 行` : '') : '单 Sheet Excel 或 CSV' }}</n-text>
            </n-space>
          </n-form-item>
      <section class="upload-history"><h3>历史上传（{{ uploads.length }}）</h3><n-text depth="3">仅保存在当前浏览器，刷新或重新开始后可复用。</n-text>
        <p v-if="!uploads.length">暂无历史上传</p><ul v-else><li v-for="u in uploads" :key="u.id"><div><strong>{{ u.name }}</strong><small>{{ u.rows.toLocaleString() }} 行 · {{ new Date(u.at).toLocaleString() }}</small></div><n-space><n-button size="small" :disabled="!!operation" @click="reuseUpload(u.id)">载入</n-button><n-popconfirm @positive-click="deleteUpload(u.id)" positive-text="删除副本" negative-text="取消"><template #trigger><n-button size="small" :disabled="!!operation">删除</n-button></template>删除「{{ u.name }}」的历史副本？不会删除原文件。</n-popconfirm></n-space></li></ul>
        <n-alert v-if="archiveWarning" type="warning">{{ archiveWarning }}</n-alert></section>
      <section v-if="profile"><h3>选择参与预测的字段</h3><p>已选 {{ selected.length }} / {{ profile.columns.length }} 个字段</p>
        <n-checkbox :checked="selected.length===profile.columns.length" :indeterminate="selected.length>0 && selected.length<profile.columns.length" @update:checked="all=>selectColumns(all?profile.columns:[])">全选</n-checkbox>
        <n-checkbox-group :value="selected" @update:value="selectColumns"><n-space><n-checkbox v-for="col in profile.columns" :key="col" :value="col">{{ col }}</n-checkbox></n-space></n-checkbox-group>
      </section>
      <n-alert v-if="operation || notice" :type="error ? 'error' : 'info'" role="status">{{ operation ? `正在${operation}…` : notice }}</n-alert>
    </n-card>
<n-card title="表结构脱敏画像与前后行数据预览" size="small">      <template v-if="profile">
        <p>{{ selected.length ? '预览字段：'+selected.join('、') : '请至少选择一个字段' }}</p>
        <div v-for="[key,label] in [['first10','前 10 行'],['last5','末 5 行']]" :key="key" class="sample">
          <h3>{{ label }} · 原表顺序</h3>
          <table><thead><tr><th v-for="col in selected" :key="col">{{ col }}</th></tr></thead>
            <tbody><tr v-for="(row,i) in profile.preview[key]" :key="i"><td v-for="j in indexes" :key="j">{{ row[j] ?? '—' }}</td></tr></tbody>
          </table>
        </div>
      </template>
<n-empty v-else description="上传数据后显示字段与首尾样例" /></n-card><footer class="step-footer"><n-button type="primary" :disabled="!profile || !selected.length || !!operation" @click="step=2; notice=''">下一步：填写预测需求</n-button></footer></div>
    <div v-else>
      <n-card v-if="step<4" :title="stages[step-1][0]" size="small" :segmented="true">
        <template #header-extra><n-button text :disabled="!!operation" @click="step--; notice=''">上一步</n-button></template>
        <p>当前数据表：{{ file.name }}</p><p>可用字段：{{ selected.join('、') }}</p>
        <n-form label-placement="top" :disabled="!!operation">
          <template v-if="step===2"><n-form-item label="预测需求"><n-input v-model:value="demand" type="textarea" :autosize="{minRows:2,maxRows:5}" placeholder="例如：按平台 × SKU 预测未来 28 天销量，取 2025-05-01 至 2026-10-30 的数据，倒序预览。" /></n-form-item>
          <n-form-item label="任务解析与分析模型"><n-select v-model:value="model" :options="models" /></n-form-item>
          <n-button v-if="model!=='local'" :loading="operation==='解析'" :disabled="!!operation || !demand.trim()" @click="parse">解析任务</n-button>
          <section class="role-panel"><h3>确认字段用途</h3><p>可以先让模型填写，也可以直接选择。不参与预测的字段留空即可。</p>
          <div class="role-grid"><n-form-item label="时间字段 · 按哪个时间排列？（必选）"><n-select v-model:value="plan.time_col" filterable clearable :options="choices('time_col')" placeholder="选择日期或时间列" /></n-form-item>
          <n-form-item label="分组字段 · 按什么分别预测？"><n-select v-model:value="plan.id_col" multiple filterable :options="choices('id_col')" placeholder="可不选，例如平台和 SKU" /></n-form-item>
          <n-form-item label="预测字段 · 要预测什么？（必选）"><n-select v-model:value="plan.target_cols" multiple filterable :options="choices('target_cols')" placeholder="选择一个或多个目标" /></n-form-item>
          <n-form-item label="特征字段 · 预测时还要参考什么？"><n-select :value="featureCols" multiple filterable :options="choices('past_covariates').map(o=>({...o,disabled:o.disabled && !featureCols.includes(o.value)}))" @update:value="setFeatures" placeholder="可不选，例如活动排期" /></n-form-item></div>
          <div v-if="featureCols.length"><h4>做预测时，未来的特征值是否已经知道？</h4><n-space v-for="col in selected.filter(c=>featureCols.includes(c))" :key="col" align="center"><strong>{{ col }}</strong><n-radio-group :value="plan.known_future_covariates.includes(col)" @update:value="v=>featureType(col,v)"><n-radio-button :value="false">仅有历史</n-radio-button><n-radio-button :value="true">未来已知</n-radio-button></n-radio-group></n-space><p>选「未来已知」时，每个分组都需要提供整个预测期的特征值。</p></div>
          <h4>排序与取数范围</h4><p>按时间字段的原值作字符串比较，包含两端。留空不限；使用与原表一致的格式。范围作用于所有输入行，包括未来特征行。</p>
          <div class="role-grid"><n-form-item label="起始值（可选）"><n-input v-model:value="scope.start" placeholder="例如 2026-08-01" /></n-form-item><n-form-item label="截止值（可选）"><n-input v-model:value="scope.end" placeholder="例如 2026-10-31" /></n-form-item><n-form-item label="数据预览顺序"><n-radio-group v-model:value="scope.order"><n-radio-button value="asc">正序</n-radio-button><n-radio-button value="desc">倒序</n-radio-button></n-radio-group></n-form-item></div>
          <n-form-item label="预测未来多远？"><n-space><n-input-number v-model:value="scope.amount" :min="1" :precision="0" /><n-select style="width:100px" v-model:value="scope.unit" :options="Object.entries(units).map(([value,label])=>({value,label}))" /></n-space></n-form-item>
          <n-form-item v-if="ambiguous" label="确认每步数据间隔"><n-select filterable tag v-model:value="scope.interval" :options="frequencyOptions" placeholder="选择或输入，例如 30min" /></n-form-item>
          <n-alert v-if="ready" type="info" :show-icon="false">{{ plan.id_col.length ? '按 '+plan.id_col.join(' × ')+' 分组' : '不分组' }}，预测 {{ plan.target_cols.join('、') }} 未来 {{ scope.amount }} {{ units[scope.unit] }}。{{ featureCols.length?'参考：'+featureCols.join('、'):'不使用额外特征' }}。</n-alert>
          <n-button :disabled="!!operation || !ready" @click="checkScope(false)">核对取数范围</n-button><p v-if="checked">统一预测期：{{ formatTime(checked.forecast_start) }} 至 {{ formatTime(checked.forecast_end) }}。符合范围 {{ checked.rows }} 行；间隔 {{ checked.granularity }}，每组预测 {{ checked.prediction_length }} 步。排序字段前 5 个值：{{ checked.preview.map(r=>r[plan.time_col]).join('、') }}</p>
          </section><n-collapse v-model:expanded-names="expanded"><n-collapse-item title="技术详情：任务 JSON（只读）" name="task"><pre>{{ task }}</pre></n-collapse-item></n-collapse>
          </template><section v-if="step===3">
              <n-form-item label="推理批大小（目标和特征都计入，1 至 256）"><n-input-number v-model:value="settings.batch_size" :min="1" :max="256" :precision="0" /></n-form-item>
              <n-form-item label="上下文步数"><n-input-number v-model:value="settings.context_length" :min="2" placeholder="模型默认" /></n-form-item>
              <p>已确认：基准时间 {{ formatTime(checked?.cutoff) }}；统一预测期 {{ formatTime(checked?.forecast_start) }} 至 {{ formatTime(checked?.forecast_end) }}。未来 {{ scope.amount }} {{ units[scope.unit] }}，每步 {{ plan.granularity }}，每组 {{ plan.prediction_length }} 个预测值。模型按时间正序读取历史。</p>
              <n-form-item label="推理方式"><n-radio-group v-model:value="settings.inference_mode"><n-radio-button value="direct">直接多步</n-radio-button><n-radio-button value="recursive">逐步递归</n-radio-button></n-radio-group></n-form-item>
              <n-form-item label="分位数"><n-input v-model:value="quantiles" /></n-form-item>
              <n-checkbox v-model:checked="settings.cross_learning">跨系列学习</n-checkbox>
            </section>
        </n-form>
        <template #footer>
          <n-space vertical>
            <n-space><n-button v-if="step===2" type="primary" :disabled="!!operation || !ready" @click="checked ? (step=3) : checkScope(true)">下一步：调参与运行</n-button><n-button v-else type="primary" :loading="operation==='预测'" :disabled="!!operation || !profile || !ready" @click="predict">运行预测</n-button></n-space>
            <n-alert v-if="operation || notice" :type="error ? 'error' : 'info'" :show-icon="false" role="status">{{ operation ? `正在${operation}…` : notice }}</n-alert>
          </n-space>
        </template>
      </n-card>
      <div v-if="step===4" class="results"><n-alert v-if="notice" :type="error?'error':'info'">{{ notice }}</n-alert>
        <ForecastReport :result="result" :file-name="file.name" :busy="operation==='导出'" @download="download" />
      </div>
    </div>
    </main>
  </AppPage>
</template>

<style scoped>
.top {display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;margin-bottom:16px}.top h2{font-size:20px;margin:0}.surface{background:var(--n-color,#fff);border-radius:8px;padding:16px}.surface nav{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;background:#f8f9fc;border:1px solid #e8ebf2;border-radius:8px;padding:16px;margin-bottom:16px}.surface nav button{display:flex;align-items:flex-start;gap:8px;text-align:left;color:#838996;background:transparent;border:none}.surface nav button:disabled:not(.active){opacity:.55}.surface nav b{border:1px solid currentColor;border-radius:50%;width:22px;text-align:center}.surface nav .active{color:#30343a}.surface nav .active b{background:#fa5828;color:white}.surface nav small{display:block;margin-top:7px}.sample { overflow-x:auto; margin:16px 0; }
.sample table { border-collapse:collapse; }
.sample th, .sample td { padding:5px 12px; border:1px solid #8885; text-align:left; white-space:nowrap; }
.workspace { display:grid; grid-template-columns:minmax(280px, .82fr) minmax(0, 1.18fr); align-items:start; gap:15px; }
.upload-history ul{list-style:none;padding:0;max-height:240px;overflow:auto}.upload-history li{display:flex;align-items:center;justify-content:space-between;gap:10px;border-bottom:1px solid #ddd5;padding:8px 0}.upload-history small{display:block;color:#687180}.upload-history strong{overflow-wrap:anywhere}.role-panel{margin:16px 0;padding:16px;border:1px solid #e4e7ee;border-radius:8px}.role-panel h3{margin:0}.role-panel p{color:#657080;margin:6px 0 14px}.role-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,280px),1fr));gap:0 18px}.step-footer { grid-column:1/-1; display:flex; justify-content:flex-end; border-top:1px solid #e8ebf2; padding-top:14px; }
.results { display:grid; gap:15px; min-width:0; }
.empty-chart { margin:90px 0; }
pre { overflow:auto; max-height:360px; white-space:pre-wrap; overflow-wrap:anywhere; }
@media(max-width:1000px) { .surface nav{grid-template-columns:1fr 1fr} .workspace { grid-template-columns:minmax(0,1fr); } }
</style>
