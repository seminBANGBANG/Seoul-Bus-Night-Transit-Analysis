"""Second-stage interpretation for the completed A-method screening results."""
from __future__ import annotations
from collections import defaultdict
from pathlib import Path
import pandas as pd
import pyarrow.parquet as pq

ROOT=Path(__file__).resolve().parents[1]; A=ROOT/'data'/'analysis'; QA=ROOT/'data'/'qa'
DETAIL=A/'서울버스_노선_정류장_월_시간대_분석준비_2025.parquet'; NIGHT={23,0,1,2,3,4,5}

def main():
    annual=pd.read_csv(A/'정류장_수요서비스기회_A안_종합_2025.csv',encoding='utf-8-sig',dtype={'stop_id':'string','route_id':'string'})
    monthly=pd.read_csv(A/'정류장_수요서비스기회_A안_월별_2025.csv',encoding='utf-8-sig',dtype={'stop_id':'string'})
    priority=annual.loc[annual.first_priority_month_count.ge(3)].copy()
    priority['boarding_to_alighting_ratio']=priority.annual_boarding_count.div(priority.annual_alighting_count.where(priority.annual_alighting_count.gt(0)))
    priority['demand_flow_type']='승차·하차 균형형'
    priority.loc[priority.boarding_to_alighting_ratio.ge(1.25),'demand_flow_type']='승차 중심 출발 수요형'
    priority.loc[priority.boarding_to_alighting_ratio.le(.80),'demand_flow_type']='하차 중심 도착·활동형'
    all_ids=set(priority.loc[priority.analysis_scope.eq('전체 시간대'),'stop_id'])
    night_ids=set(priority.loc[priority.analysis_scope.eq('심야 23시~05시'),'stop_id'])
    overlap=pd.DataFrame({'stop_id':sorted(all_ids|night_ids)})
    meta=priority.sort_values('first_priority_month_count',ascending=False).drop_duplicates('stop_id')[['stop_id','stop_name','gu_name','longitude','latitude']]
    overlap=overlap.merge(meta,on='stop_id',how='left').assign(
        overall_priority_flag=lambda x:x.stop_id.isin(all_ids).astype('int8'), night_priority_flag=lambda x:x.stop_id.isin(night_ids).astype('int8'))
    overlap['scope_signal_type']='전체 시간대만'
    overlap.loc[overlap.night_priority_flag.eq(1)&overlap.overall_priority_flag.eq(0),'scope_signal_type']='심야만'
    overlap.loc[overlap.night_priority_flag.eq(1)&overlap.overall_priority_flag.eq(1),'scope_signal_type']='전체·심야 공통'
    priority.to_csv(A/'정류장_A안_우선점검_해석지표_2025.csv',index=False,encoding='utf-8-sig')
    overlap.to_csv(A/'정류장_A안_전체심야_공통차이_2025.csv',index=False,encoding='utf-8-sig')

    # Threshold sensitivity: same indicators, alternative percentile cutoffs.
    sens=[]
    for scope, d in annual.groupby('analysis_scope'):
        for q in [.20,.25,.30]:
            hd=d.mean_daily_boarding_count.ge(d.mean_daily_boarding_count.quantile(1-q))
            ls=d.mean_daily_service_opportunity_count.le(d.mean_daily_service_opportunity_count.quantile(q))
            hp=d.mean_boarding_per_stop_service_opportunity.ge(d.mean_boarding_per_stop_service_opportunity.quantile(1-q)) & d.ratio_eligible_flag.eq(1)
            candidate=hd&ls&hp
            baseline=d.a_screening_tier.eq('1단계 우선 점검')
            sens.append((scope,q,int(candidate.sum()),int((candidate&baseline).sum()),int(baseline.sum())))
    pd.DataFrame(sens,columns=['analysis_scope','percentile_cutoff','first_priority_stop_count','baseline_overlap_count','baseline_first_priority_count']).to_csv(A/'정류장_A안_사분위수_민감도_2025.csv',index=False,encoding='utf-8-sig')

    # Route composition and hourly patterns only for recurrent priority stops.
    targets=set(priority.stop_id); route_totals=defaultdict(lambda:[0.,0.,0.]); hour_totals=defaultdict(lambda:[0.,0.,0.])
    pf=pq.ParquetFile(DETAIL)
    for batch in pf.iter_batches(batch_size=300000,columns=['year_month','hour','stop_id','route_id','boarding_count','alighting_count','bus_operation_count']):
        f=batch.to_pandas(); f['stop_id']=f.stop_id.astype('string'); f=f.loc[f.stop_id.isin(targets)]
        if f.empty: continue
        for scope, sub in [('전체 시간대',f),('심야 23시~05시',f.loc[f.hour.isin(NIGHT)])]:
            wanted=set(priority.loc[priority.analysis_scope.eq(scope),'stop_id']); sub=sub.loc[sub.stop_id.isin(wanted)]
            if sub.empty: continue
            for r in sub.groupby(['stop_id','route_id'],as_index=False)[['boarding_count','alighting_count','bus_operation_count']].sum().itertuples(index=False):
                v=route_totals[(scope,str(r.stop_id),str(r.route_id))]; v[0]+=r.boarding_count;v[1]+=r.alighting_count;v[2]+=r.bus_operation_count
            for r in sub.groupby(['stop_id','hour'],as_index=False)[['boarding_count','alighting_count','bus_operation_count']].sum().itertuples(index=False):
                v=hour_totals[(scope,str(r.stop_id),int(r.hour))]; v[0]+=r.boarding_count;v[1]+=r.alighting_count;v[2]+=r.bus_operation_count
    routes=pd.DataFrame([{'analysis_scope':k[0],'stop_id':k[1],'route_id':k[2],'boarding_count':v[0],'alighting_count':v[1],'bus_operation_count':v[2]} for k,v in route_totals.items()])
    ref=pd.read_csv(A.parent/'reference'/'노선_기준정보_2025.csv',encoding='utf-8-sig',dtype={'route_id':'string'})
    routes['route_id']=routes.route_id.astype('string'); routes=routes.merge(meta[['stop_id','stop_name','gu_name']],on='stop_id',how='left').merge(ref,on='route_id',how='left')
    routes['boarding_per_stop_service_opportunity']=routes.boarding_count.div(routes.bus_operation_count.where(routes.bus_operation_count.gt(0)))
    routes['route_boarding_share_at_stop']=routes.boarding_count/routes.groupby(['analysis_scope','stop_id']).boarding_count.transform('sum')
    routes['route_rank_at_stop']=routes.groupby(['analysis_scope','stop_id']).boarding_count.rank(method='dense',ascending=False).astype('Int64')
    routes.to_csv(A/'정류장_A안_우선점검_연결노선_2025.csv',index=False,encoding='utf-8-sig')
    hours=pd.DataFrame([{'analysis_scope':k[0],'stop_id':k[1],'hour':k[2],'boarding_count':v[0],'alighting_count':v[1],'bus_operation_count':v[2]} for k,v in hour_totals.items()])
    hours=hours.merge(meta,on='stop_id',how='left'); hours['boarding_per_stop_service_opportunity']=hours.boarding_count.div(hours.bus_operation_count.where(hours.bus_operation_count.gt(0)))
    hours.to_csv(A/'정류장_A안_우선점검_시간대패턴_2025.csv',index=False,encoding='utf-8-sig')
    pd.DataFrame([('priority_rows',len(priority)),('overlap_rows',len(overlap)),('route_composition_rows',len(routes)),('hour_pattern_rows',len(hours)),('priority_missing_route_name',int(routes.route_name.isna().sum()))],columns=['check_item','value']).to_csv(QA/'A안_상세해석_품질검사_2025.csv',index=False,encoding='utf-8-sig')
    print(f'완료: 우선 정류장 {len(priority)}행, 연결 노선 {len(routes)}행, 시간대 {len(hours)}행')
if __name__=='__main__': main()
