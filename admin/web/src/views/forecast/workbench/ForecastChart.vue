<script setup>
import { onMounted, onBeforeUnmount, ref, watch } from 'vue'
import { useThemeVars } from 'naive-ui'
import chartUrl from '@studio/vendor/echarts.min.js?url'
const props=defineProps({result:{type:Object,required:true},group:{type:Object,required:true}})
const host=ref(null), error=ref(''), theme=useThemeVars()
let chart, observer
function draw() {
  if (!chart) return
  const {result,group}=props
  const match=r=>r.item_id===group.series && r.target_name===group.target
  const past=result.history.filter(match), pred=result.forecast.filter(match)
  const levels=result.settings.quantile_levels, low=levels[0], high=levels.at(-1)
  const future=values=>Array(past.length).fill(null).concat(values)
  const line=(name,data,color)=>({name,type:'line',data,showSymbol:false,itemStyle:{color},lineStyle:{color}})
  const primary=theme.value.primaryColor, text=theme.value.textColor2
  const series=[line('历史值',past.map(r=>r.value),text),line('预测中位数',future(pred.map(r=>r['0.5'])),primary)]
  if (levels.length>1) {
    const base={type:'line',stack:'band',stackStrategy:'all',symbol:'none',lineStyle:{opacity:0},tooltip:{show:false},silent:true}
    series.unshift({...base,data:future(pred.map(r=>r[low]))},{...base,name:`P${Math.round(low*100)}–P${Math.round(high*100)}`,data:future(pred.map(r=>r[high]-r[low])),areaStyle:{color:primary,opacity:.2},itemStyle:{color:primary}})
  }
  chart.setOption({animation:false,textStyle:{color:text},legend:{textStyle:{color:text},data:series.map(s=>s.name).filter(Boolean)},tooltip:{trigger:'axis',renderMode:'richText'},grid:{left:52,right:20,top:56,bottom:65},xAxis:{type:'category',boundaryGap:false,data:[...past,...pred].map(r=>r.timestamp.replace('T',' ').slice(0,19))},yAxis:{type:'value',scale:true,splitLine:{lineStyle:{color:theme.value.dividerColor}}},dataZoom:[{type:'inside'},{type:'slider',height:18}],series},true)
}
onMounted(async()=>{
  try {
    if (!window.echarts) await new Promise((resolve,reject)=>{const script=document.createElement('script');script.src=chartUrl;script.onload=resolve;script.onerror=reject;document.head.appendChild(script)})
    if (!host.value) return
    chart=window.echarts.init(host.value); observer=new ResizeObserver(()=>chart.resize());observer.observe(host.value);draw()
  } catch { error.value='图表加载失败，请刷新后重试。' }
})
watch([()=>props.group,()=>props.result,theme],draw)
onBeforeUnmount(()=>{observer?.disconnect();chart?.dispose()})
</script>
<template><n-alert v-if="error" type="error">{{ error }}</n-alert><div ref="host" class="chart" aria-label="历史与预测图表" /></template>
<style scoped>.chart { height:350px; width:100%; margin-top:16px; }</style>
