"""서울 심야버스 PDF 3종. Python 3.11+, pymupdf, fonttools.
python build_pdf.py --out . / NotoSansKR-VF.ttf 또는 NotoSansCJKkr-Regular/Bold.otf
글꼴 경로는 PORTFOLIO_FONT_DIR로 지정한다. 원자료 없이 검증된 집계로 렌더링한다.
"""
import argparse
import os
from pathlib import Path
import hashlib
from tempfile import TemporaryDirectory
import pymupdf as pdf
from fontTools.ttLib import TTFont
from fontTools import subset
from fontTools.varLib.instancer import instantiateVariableFont

NAVY="#102743"
SLATE="#334963"
AMBER="#FFCF67"
CYAN="#55CAC9"
PAPER="#F9F7EF"
GRAY="#55677A"
WHITE="#FFFFFF"
PALE="#DBE2E6"
MUTED="#BBCBDA"
TEAL="#006D70"
RUST="#006D70"
APPROVED='4c6e7d82b4a7489fe06f43d47ea643049d119db9a55730b9a06d9655b0d9ae8b'
FONTS={}
HOURS=["23","00","01","02","03","04"]
BOARD=[89064,29457,8543,5512,4933,26545]
NIGHT=[1.44,14.84,28.41,23.65,20.34,11.32]
DISTRICTS=[
    ("강북구",1,1,1,1,2,2,1,1),
    ("관악구",3,2,3,3,3,4,2,2),
    ("마포구",2,3,2,4,1,1,3,3),
    ("광진구",5,5,5,5,5,6,5,4),
    ("용산구",5,7,4,7,4,3,4,6),
    ("강서구",4,4,6,2,9,9,6,5)]
COLUMNS=["기본","-5"," +5","-10","+10","CV 제외","인구","월 제외"]
CODE=[
    'x["B안 점수"] = demand.rank(pct=True) + (1 - operation.rank(pct=True)) + pressure.rank(pct=True)',
    'x["B안"] = x["B안 점수"].ge(x["B안 점수"].quantile(0.95))',
    'demand_z = stable_z(np.log1p(demand))',
    'operation_z = stable_z(np.log1p(operation))',
    'x["C안 점수"] = demand_z - operation_z',
    'x["C안"] = x["C안 점수"].ge(x["C안 점수"].quantile(0.95))',
    'x["충족 기준 수"] = x[["A안", "B안", "C안"]].sum(axis=1)']


def color(s):
    return tuple(int(s[i:i+2],16)/255 for i in (1,3,5))


def fonts(tmp):
    root=Path(os.getenv("PORTFOLIO_FONT_DIR","/usr/share/fonts/opentype/noto"))
    source=Path(__file__).read_text(encoding="utf8")+"".join(chr(i) for i in range(32,127))
    for key,style in [("R","Regular"),("B","Bold")]:
        paths=[root/f"NotoSansCJKkr-{style}.otf",root/f"NotoSansCJK-{style}.ttc",
               root/"NotoSansKR-VF.ttf",Path(os.getenv("WINDIR","/nonexistent"))/"Fonts/NotoSansKR-VF.ttf"]
        path=next((x for x in paths if x.is_file()),None)
        if path is None:
            raise FileNotFoundError("Noto Sans KR / PORTFOLIO_FONT_DIR")
        f=TTFont(path,fontNumber=1 if path.suffix==".ttc" else -1)
        if "fvar" in f:
            instantiateVariableFont(f,{"wght":700 if key=="B" else 400},inplace=True)
        sub=subset.Subsetter(options=subset.Options(retain_gids=True))
        sub.populate(text=source)
        sub.subset(f)
        dest=Path(tmp)/(key+(".otf" if "CFF " in f else ".ttf"))
        f.save(dest)
        FONTS[key]=pdf.Font(fontfile=str(dest))


class Page:
    def __init__(self,doc,w=960,h=540,dark=False):
        self.p=doc.new_page(width=w,height=h)
        self.w=w
        self.h=h
        self.bg=NAVY if dark else PAPER
        self.ink=WHITE if dark else NAVY
        self.sub=MUTED if dark else GRAY
        self.accent=AMBER if dark else RUST
        self.rect(0,0,w,h,self.bg)
        for k,f in FONTS.items():
            self.p.insert_font(fontname="Kr"+k,fontbuffer=f.buffer)

    def rect(self,x,y,w,h,fill):
        self.p.draw_rect(pdf.Rect(x,y,x+w,y+h),color=None,fill=color(fill))

    def line(self,x,y,x2,y2,c=PALE,width=1):
        self.p.draw_line((x,y),(x2,y2),color=color(c),width=width)

    def dot(self,x,y,r,c):
        self.p.draw_circle((x,y),r,color=None,fill=color(c))

    def text(self,x,y,s,size=17,c=None,b=False,w=None,align="left",gap=1.5):
        k="B" if b else "R"
        measure=lambda a:FONTS[k].text_length(a,fontsize=size)
        lines=[]
        for block in s.split("\n"):
            row=""
            for word in block.split(" "):
                trial=(row+" "+word).strip()
                if w and row and measure(trial)>w:
                    lines.append(row)
                    row=word
                else:
                    row=trial
            lines.append(row)
        for row in lines:
            length=measure(row)
            if w and length>w+0.1:
                raise ValueError(row)
            left=x if align=="left" else x+(w-length)*(1 if align=="right" else .5)
            if left<0 or left+length>self.w or y+size*1.3>self.h:
                raise ValueError((row,left,y))
            self.p.insert_text((left,y+size),row,fontsize=size,fontname="Kr"+k,color=color(c or self.ink))
            y+=size*gap
        return y

    def head(self,tag,title,sub):
        self.text(56,29,tag,12,self.ink,True)
        self.text(748,29,"23:00 — 04:59",12,self.ink,True,156,"right")
        self.line(56,55,904,55,self.sub,1.1)
        self.text(56,78,title,30,self.ink,True,848)
        self.text(56,119,sub,15,self.ink,False,848)

    def foot(self,n,total,kind):
        self.line(46,496,914,496,SLATE if self.bg==NAVY else PALE)
        self.text(56,505,kind+"   /   서울시 전체 버스 및 N버스   ·   2025년 1–12월",11,self.sub)
        self.text(730,505,f"방세민   /   {n:02d}  —  {total:02d}",11,self.sub,True,174,"right")


def cover(doc,kind,title,subtitle):
    p=Page(doc,dark=True)
    p.text(56,29,"SEOUL    /    NIGHT BUS    +    TEAM STUDY",12,WHITE,True)
    p.text(745,29,"23:00 — 04:59",12,WHITE,True,159,"right")
    p.line(56,55,904,55,MUTED)
    p.text(56,105,"서울시 전체 버스    /    2025년 1–12월",15,AMBER,True)
    p.text(56,158,title,43,WHITE,True,850,gap=1.35)
    p.text(56,308,subtitle,17,WHITE)
    p.line(65,380,892,380,CYAN,3)
    for i,h in enumerate(HOURS):
        x=65+i*165
        p.dot(x,380,7,AMBER if i==0 else CYAN)
        p.text(x-18,396,h+"시",14,WHITE,True,42,"center")
    p.text(56,505,"방세민   /   데이터 분석 팀 프로젝트   ·   2025년 서울 버스" if "개인" in kind else "5팀   /   심야 분석   ·   방법론과 발표 구성 방세민   /   탐색·시각화와 코드 통합 팀원",11,MUTED)


def slide(doc,n,kind,title,sub,dark=False):
    p=Page(doc,dark=dark)
    section=["SCOPE","SCOPE","SCOPE","DATA","METHOD","METHOD","QUALITY","DEMAND","N BUS","N BUS","N BUS","SELECTION","SELECTION","CHECK","CONTEXT","RANKING","SYNTHESIS","NEXT STEP","APPENDIX","APPENDIX","APPENDIX","APPENDIX"][n-1]
    p.head(f"SEOUL    /    NIGHT BUS    +    {n-1:02d} / {section}",title,sub)
    p.foot(n,22,"팀 분석   ·   심야 파트")
    return p


def rows(p,values):
    height=302/len(values)
    for i,(label,body) in enumerate(values):
        y=166+i*height
        p.line(46,y,914,y,SLATE if p.bg==NAVY else PALE)
        p.text(48,y+17,label,19,p.accent,True,208)
        end=p.text(268,y+17,body,17,p.ink,False,633,gap=1.45)
        assert end<y+height+2,(label,end,y+height)


def feature(p,number,label,body,detail):
    p.text(46,171,number,70,p.accent,True,405)
    p.text(48,263,label,19,p.ink,True,395)
    p.line(463,163,463,439,SLATE if p.bg==NAVY else PALE)
    p.text(495,173,body,20,p.ink,True,408)
    p.text(495,290,detail,17,p.sub,False,408)


def bars(p,labels,values,unit,fmt,color1=AMBER):
    maximum=max(values)
    p.text(48,159,unit,13,p.sub,True)
    for i,(label,val) in enumerate(zip(labels,values)):
        y=194+40*i
        p.text(48,y-3,label,15,p.ink,True,116)
        p.rect(175,y,590,16,SLATE if p.bg==NAVY else PALE)
        p.rect(175,y,590*val/maximum,16,color1)
        p.text(780,y-4,format(val,fmt),15,p.ink,True,116,"right")


def quality(p):
    data=[("범위","24시간 전체","심야 6시간"),("원자료 행","10,221,000","2,555,250"),
          ("중복 판정","배치 내부 17,042","월 전체 11,461"),
          ("승차 양수 · 운행 0","제거 전 3,877","제거 후 2,869")]
    for i,row in enumerate(data):
        y=169+i*53
        p.line(46,y,914,y,PALE)
        for j,item in enumerate(row):
            p.text(48+j*290,y+12,item,17,TEAL if j==2 else NAVY,i==0 or j==2)
    p.text(48,396,"24시간도 월 전체로 중복을 제거하면 17,046행이 빠지고 운행 0 사례는 3,876행입니다.",15,SLATE)
    p.text(48,433,"심야에서는 승차 14,033건을 수요 현황에 남기고 비율과 후보 계산에서만 제외했습니다.",15,RUST,True)


def methods(p):
    for i,(name,tag,body) in enumerate([
        ("A","동시 조건","일평균 승차와 회당 승차는 각각 75백분위 이상, 일평균 운행은 25백분위 이하입니다."),
        ("B","백분위 순위","승차 순위와 저운행 순위, 회당 승차 순위를 더해 점수의 95백분위 이상을 고릅니다."),
        ("C","표준화한 격차","승차와 운행에 log1p를 적용한 뒤 표준점수 차이가 95백분위 이상인 곳을 고릅니다.")]):
        x=48+i*296
        p.text(x,161,name,49,AMBER if i==0 else CYAN,True)
        p.text(x,233,tag,21,p.ink,True)
        p.line(x,277,x+260,277,SLATE if p.bg==NAVY else PALE)
        p.text(x,302,body,16,p.sub,False,262)
    p.text(48,444,"같은 입력에서 기준을 달리한 비교입니다. 독립적인 검증으로 해석하지 않습니다.",14,p.ink,True)


def candidates(p):
    p.text(48,164,"353",80,p.accent,True)
    p.text(49,264,"우선 점검 정류장",20,p.ink,True)
    p.text(49,324,"B와 C가 겹친 353곳 중 34곳은 A도 충족했습니다.",16,p.sub,False,305)
    p.text(49,405,"원본 재계산 결과 353개 ID 모두 일치",14,p.ink,True)
    for i,(label,n) in enumerate([("A",34),("B",528),("C",528),("두 기준 이상",353),("세 기준 모두",34)]):
        y=165+i*53
        p.text(385,y,label,14,p.ink,True)
        p.rect(505,y+3,320,16,SLATE if p.bg==NAVY else PALE)
        p.rect(505,y+3,320*n/528,16,AMBER if i>=3 else CYAN)
        p.text(839,y,str(n),14,p.ink,True,71,"right")
    p.text(386,444,"분모 10,547곳   /   기준별 후보 수는 중복 집계",13,p.sub)


def matrix(p):
    for i,key in enumerate(COLUMNS):
        p.text(167+i*87,165,key,13,p.sub,True,80,"center")
    for j,row in enumerate(DISTRICTS):
        y=199+j*38
        p.text(48,y+4,row[0],15,p.ink,True)
        for i,rank in enumerate(row[1:]):
            x=167+i*87
            p.rect(x,y,80,32,TEAL if rank<=5 else PALE)
            p.text(x,y+5,str(rank),14,WHITE if rank<=5 else SLATE,True,80,"center")
        p.text(869,y+4,str(sum(v<=5 for v in row[1:]))+"/8",14,p.accent,True)
    p.text(48,446,"색상은 상위 5위권입니다. 가중치 열은 후보 비율의 변경 폭(%p)이며 동점은 같은 순위입니다.",14,p.sub)


def stability(p):
    p.text(46,171,"0.9692",59,p.accent,True)
    p.text(48,254,"후보 집합의 Jaccard 유사도",18,p.ink,True)
    p.text(48,308,"1·12월을 제외해도 346곳이 공통입니다. 두 집합의 합집합은 357곳입니다.",16,p.sub,False,390)
    p.text(506,171,"0.2911",59,TEAL if p.bg!=NAVY else CYAN,True)
    p.text(508,254,"후보의 월별 회당 승차 CV 중앙값",18,p.ink,True)
    p.text(508,308,"유효 월이 6개월 이상이면 월별 회당 승차의 표본 표준편차를 평균으로 나눕니다.",16,p.sub,False,386)
    p.line(463,155,463,416,PALE)
    p.text(48,442,"기본 353곳   /   의심 월 제외 350곳   /   CV는 실제 배차 간격의 변동을 측정하지 않습니다.",14,p.ink,True)


def finish(doc,out,name):
    doc.set_metadata({"title":"서울 심야버스 | "+name,"author":"방세민"})
    doc.save(out/(name+".pdf"),garbage=4,deflate=True)
    doc.close()

MONTHLY = [(141428,163174),(154597,254437),(162479,249677),(167747,262022),
           (168765,251621),(166592,242095),(168629,247386),(164030,249147),
           (174092,269694),(155710,242448),(163770,224834),(180409,137098)]
LIVING = [("강북구",24.00,35.08),("관악구",21.14,21.14),("마포구",23.84,26.44),
          ("광진구",12.91,14.22),("용산구",25.62,27.09),("강서구",9.86,16.58)]


def monthly(p):
    p.text(52,161,"일평균 기록 수   /   천 건",13,GRAY,True)
    for tick in [0,100,200,300]:
        y=415-tick*.73
        p.line(98,y,665,y,PALE)
        p.text(46,y-9,str(tick),12,GRAY,False,40,"right")
    for i in range(12):
        p.text(90+50*i,424,str(i+1)+"월",12,GRAY,False,34,"center")
    for j,c in enumerate([AMBER,TEAL]):
        prev=None
        for i,values in enumerate(MONTHLY):
            x,y=107+i*50,415-values[j]*.00073
            if prev:
                p.line(*prev,x,y,c,2.5)
            p.dot(x,y,4.1,c)
            prev=x,y
    p.text(702,184,"승차",17,RUST,True)
    p.rect(681,190,12,12,AMBER)
    p.text(702,220,"통과 운행",17,TEAL,True)
    p.rect(681,226,12,12,TEAL)
    p.text(681,278,"1월과 12월은 운행합계가 월 중앙값의 80% 미만입니다.",16,NAVY,True,222)
    p.text(681,361,"실제 운행 감소와 기록 누락을 구별할 수 없어 두 달을 제외한 결과도 확인했습니다.",14,GRAY,False,222)


def living_chart(p):
    p.text(48,164,"생활인구 천 명당 일평균 기록 수   /   기본 순위 상위 6곳",13,GRAY,True)
    p.text(720,164,"승차",13,RUST,True)
    p.text(820,164,"운행",13,TEAL,True)
    for i,(name,demand,op) in enumerate(LIVING):
        y=202+i*39
        p.text(48,y,name,15,NAVY,True)
        for j,v in enumerate([demand,op]):
            p.rect(145,y+j*12,14*v,9,AMBER if j==0 else TEAL)
        p.text(720,y,f"{demand:.2f}",15,NAVY)
        p.text(820,y,f"{op:.2f}",15,NAVY)
    p.text(48,452,"25개 자치구의 승차 중앙값은 16.457건입니다. 생활인구는 체류 규모이며 미탑승을 나타내지 않습니다.",14,GRAY)


def cv_chart(p):
    p.text(48,172,"월별 운행당 승차 CV   /   계산 가능 351곳",15,TEAL,True)
    counts=[1,17,175,135,12,6,2,1,0,0,2]
    for i,v in enumerate(counts):
        x=52+i*46
        p.rect(x,413-v*.99,35,v*.99,TEAL if i not in (2,3) else AMBER)
        if v:
            p.text(x,391-v*.99,str(v),11,NAVY,True,35,"center")
        p.text(x-2,424,("%.1f"%(i/10) if i<10 else "1 이상"),10,GRAY,False,40,"center")
    p.line(48,414,555,414,GRAY)
    p.text(610,186,"0.2911",48,TEAL,True)
    p.text(610,256,"후보의 CV 중앙값",18,NAVY,True)
    p.text(610,302,"월별 회당 승차의 표본 표준편차를 평균으로 나눴습니다. 유효값이 6개월 미만이거나 평균이 0이면 제외합니다.",16,GRAY,False,292)
    p.text(48,460,"구간은 왼쪽 경계 포함, 오른쪽 경계 제외입니다. 실제 배차 간격의 변동을 측정하지 않습니다.",13,GRAY)


def distribution(p):
    bins=["0–1","1–5","5–10","10–25","25–50","50–100","100+"]
    values=[[476,1694,1244,467,110,33,7],[9,343,703,956,341,74,5],
            [2,47,142,494,315,84,8],[1,30,96,454,566,252,21],
            [0,10,27,153,348,215,32],[0,1,15,41,168,185,67],[0,0,4,19,39,133,116]]
    p.text(48,158,"승차 / 운행",12,GRAY,True)
    for j,name in enumerate(bins):
        p.text(130+j*74,158,name,12,GRAY,True,71,"center")
    for i,row in enumerate(values):
        y=185+36*i
        p.text(48,y+7,bins[i],12,SLATE,True)
        for j,v in enumerate(row):
            x=130+j*74
            p.rect(x,y,71,33,TEAL if v>=300 else "#C6E2DE" if v>=50 else PALE)
            p.text(x,y+6,f"{v:,}",13,WHITE if v>=300 else NAVY,True,71,"center")
    p.text(681,180,"245곳",38,TEAL,True)
    p.text(681,247,"승차와 회당 승차 상위 5%에서 공통으로 나타난 정류장입니다.",16,NAVY,True,227)
    p.text(681,342,"두 목록은 각각 528곳입니다. 운행 규모와 승차를 함께 고려했습니다.",15,GRAY,False,227)
    p.text(48,454,"셀은 정류장 수입니다. 구간은 하한 포함, 상한 제외이며 진한 색은 300곳 이상입니다.",13,GRAY)


def team(out):
    d=pdf.open()
    cover(d,"팀 발표   /   심야 파트","서울시 심야 버스\n수요·운행 불균형 분석","23시 이후, 수요는 어디에 남고 운행은 어디에서 부족해지는가")
    def page(n,title,sub,dark=False):
        return slide(d,n,"T",title,sub,dark)
    p=page(2,"승차가 많은 곳부터 점검하면 충분할까?","심야 이동 불편을 관찰 가능한 문제로 바꾸기")
    rows(p,[("시민의 경험","귀가와 이른 출근 수요가 남아 있는 시간에 운행 기회가 줄면 이동이 어려워질 수 있습니다."),
            ("비교 기준","승차가 많은 곳에는 운행도 많을 수 있습니다. 수요 규모와 기록된 운행량을 함께 비교했습니다."),
            ("점검 범위","정류장별 불균형 신호를 찾아 실제 운행 이력을 어디서부터 확인할지 정했습니다.")])
    p=page(3,"현장 점검의 우선순위를 정했습니다","팀 전체의 분석 목표   /   심야 파트")
    rows(p,[("01   시간·지역","전체 버스와 서울심야버스의 승차 집중 시간이 다를지 확인합니다."),
            ("02   정류장","승차 상위와 운행당 승차 상위의 차이를 비교하고 여러 기준에서 반복된 후보를 찾습니다."),
            ("03   안정성","조건을 바꿔도 우선 지역이 남는지 확인합니다. 월간 변동과 의심 월 제외, 자치구별 가중치 변경을 검토합니다.")])
    p=page(4,"전체 버스와 N버스는 다른 질문에 답합니다","모집단을 구분해 해석했습니다.",True)
    for i,(n,tag,body) in enumerate([("10,721곳","전체 버스 정류장","23시부터 04시 59분까지 모든 노선의 기록을 사용해 점검 후보를 선정했습니다."),("1,491곳","N버스 정류장","서울심야버스 14개 노선 안에서 시간·지역별 승차와 운행의 배분을 살폈습니다.")]):
        x=48+i*444
        p.text(x,166,n,51,AMBER if i==0 else CYAN,True)
        p.text(x,253,tag,21,WHITE,True)
        p.text(x,320,body,17,MUTED,False,388)
    p=page(5,"월 누계를 같은 단위로 비교했습니다","관측한 월의 달력일수 합을 분모로 사용했습니다.")
    rows(p,[("일평균 승차","심야 승차 합계 / 달력일수 합계. 승차는 실제 이용을 나타내며 고유 이용자 수와 구분합니다."),
            ("일평균 운행","정류장 통과 운행기록 합계 / 달력일수 합계. 차량 공급의 대리값으로 해석합니다."),
            ("회당 승차","승차 합계 / 운행 합계. 월별 비율을 단순 평균하지 않고 전체 기간의 두 합계를 나눕니다.")])
    p=page(6,"승차 규모와 운행당 승차는 다른 곳을 가리킵니다","전체 버스 10,547곳   /   일평균 승차와 운행을 구간별로 비교한 정류장 수")
    distribution(p)
    p=page(7,"품질 지표의 집계 범위를 분리했습니다","발표 원본의 24시간 배치 집계와 최종 심야 분석의 월별 집계를 대조했습니다.")
    quality(p)
    p=page(8,"전체 버스는 23시에 승차가 가장 많았습니다","1~3시 저점 뒤 4시에 다시 증가했습니다. 첫차나 출근 수요의 영향은 추가 확인이 필요합니다.")
    bars(p,[h+"시" for h in HOURS],BOARD,"전체 버스   /   달력일 기준 일평균 승차 건수  ·  2025년",",d")
    p=page(9,"N버스는 14개 노선 모두 1시에 정점이었습니다","연간 심야 승차 8,463,347건 중 1시 비중은 28.41%입니다.",True)
    bars(p,[h+"시" for h in HOURS],NIGHT,"N버스   /   시간대별 승차 비중(%)  ·  반올림한 값",".2f",CYAN)
    p=page(10,"종로·마포·강남은 승차 비중이 더 높았습니다","N버스 자치구별 승차와 운행 비중의 상관계수는 0.842입니다.")
    bars(p,["종로구","마포구","강남구","중구","용산구"],[3.898,2.756,2.524,1.955,1.682],"승차 비중 − 운행 비중(%p)   /   상위 5개 자치구, 연결된 기록 기준",".2f")
    p.text(48,438,"자치구 연결 후 승차 8,454,632건을 분모로 사용했습니다. 차이가 곧 공급 부족을 뜻하지는 않습니다.",14,GRAY)
    p=page(11,"승차 규모는 N61, 상대 격차는 N15가 가장 컸습니다","노선 비교와 정류장 사례   /   N버스")
    rows(p,[("N61","원본 승차 비중 12.74%. 비율 계산용 기록에서는 12.75%이고 운행 비중과의 차이는 −0.34%p입니다."),
            ("N15","비율 계산용 승차 비중 10.10%, 운행 비중 8.56%로 격차는 +1.54%p입니다."),
            ("정류장 사례","운행당 승차는 이태원역1번출구 12.06건, 동교동삼거리 10.19건, 발산역 8.67건입니다. 차량 내 혼잡을 직접 측정한 값은 아닙니다.")])
    p=page(12,"전체 버스에서 후보를 고르는 세 기준","운행이 양수인 정류장 10,547곳을 비교했습니다.",True)
    methods(p)
    p=page(13,"두 기준 이상에서 353곳이 반복 선정됐습니다","B와 C의 교집합은 합집합의 50.2%입니다. A의 34곳이 모두 이 교집합에 들어갑니다.")
    candidates(p)
    p=page(14,"월별 변동과 후보 집합의 변화를 구분했습니다","1·12월을 제외하고 다시 선정한 350곳 중 346곳이 공통입니다. 집합 유사도는 0.9692입니다.")
    cv_chart(p)
    p=page(15,"생활인구는 지역 규모를 해석하는 보조 지표입니다","전체 버스   /   25개 자치구의 생활인구 천 명당 일평균 승차")
    living_chart(p)
    p=page(16,"강북·관악·마포는 8개 조건에서 모두 유지됐습니다","기본 순위 상위 5위권의 6개 자치구   /   후보 비율·B점수·일평균 승차·낮은 CV를 종합")
    matrix(p)
    p=page(17,"두 분석에서 마포와 용산이 함께 나타났습니다","전체 버스 후보와 N버스 상대 배분의 해석을 구분합니다.")
    rows(p,[("N버스","승차 비중과 운행 비중의 차이가 큰 지역은 종로·마포·강남·중구·용산입니다."),
            ("전체 버스","기본 점수 상위 5위권은 강북·마포·관악·강서·광진·용산입니다. 광진과 용산은 공동 5위입니다."),
            ("교차 해석","마포와 용산에서는 서로 다른 분석의 신호가 겹쳤습니다. 실제 운행기록을 확인할 때 두 관점을 함께 검토할 수 있습니다.")])
    p=page(18,"점검 후보를 실제 운행 이력과 연결합니다","운영 개선을 결정하기 전에 확인할 사항",True)
    rows(p,[("1   우선 확인","정류장별 실제 도착·출발 시각과 막차, 결행 기록을 대조해 배차 공백 여부를 살핍니다."),
            ("2   현장 검증","차량 정원, 차내 혼잡, 기다리다 타지 못한 사람과 대체 교통수단을 확인합니다."),
            ("3   운영 판단","실제 불편의 원인이 확인된 뒤 배차 조정이나 안내 개선을 검토합니다. 정책 효과는 아직 측정하지 않았습니다.")])
    p=page(19,"데이터마다 관측 단위가 다릅니다","부록   /   2025년 1~12월, 심야 6시간")
    rows(p,[("전체 버스","팀 정제본 10,221,000행. 월·시간·노선·정류장별 승차, 하차, 운행기록과 자치구를 사용했습니다."),
            ("N버스","서울심야버스 유형을 추출한 25,223행. 시간별 승차·운행 열을 노선 및 정류장 기준정보와 연결했습니다."),
            ("생활인구","자치구·월·시간별 체류 규모입니다. 전체 버스는 단순평균, N버스는 월별 심야 평균에 달력일수 가중치를 적용했습니다.")])
    p=page(20,"1월과 12월의 운행기록이 낮았습니다","부록   /   전체 버스의 월별 심야 승차와 운행 추이. 달력일수로 나눈 일평균입니다.")
    monthly(p)
    p=page(21,"분석 코드와 검증 기록을 함께 보관했습니다","부록   /   팀 통합 실행패키지와 별도 재검산")
    rows(p,[("자료 처리","Python, pandas, NumPy, PyArrow로 Parquet을 월별로 읽고 정류장 단위로 집계했습니다."),
            ("시각화","Matplotlib과 Seaborn으로 시간대별 추세와 지역·노선 비교를 그렸습니다. 외부 지도 의존성은 최종 실행에서 제거했습니다."),
            ("재현성","기존 실행 기록은 57개 코드 셀과 결과 CSV 25개를 확인했습니다. 별도 재계산에서도 후보 ID 353개가 모두 일치했습니다.")])
    p=page(22,"주간 파트와 비교할 때 먼저 맞출 기준","부록   /   시간 범위가 다른 결과를 직접 합산하지 않습니다.")
    rows(p,[("시간","심야는 23시부터 다음 날 04시 59분까지입니다. 주간·출근 시간의 포함 범위를 별도로 명시합니다."),
            ("지표","승차와 승하차 합계를 구분하고 운행횟수의 단위와 분모를 맞춥니다."),
            ("분석 단위","정류장·노선·자치구의 결과를 구분합니다. 같은 기준으로 비교할 수 있는 결과만 연결합니다.")])
    finish(d,out,"team-presentation")

REPORT=[
("관측 가능한 질문으로 전환","01   /   문제 정의와 역할",[
("처음의 질문","8월 28일에는 연착이 막차 환승 실패로 이어지는지 살피려 했다. 그 질문에는 예정·실제 도착 시각, 환승 시간, 막차 기록이 필요했다. 확보한 자료는 월별 시간대 누계였다. 8월 31일에는 버스를 타지 못한 사람까지 승하차 자료로 파악하기 어렵다는 점을 확인했다."),
("분석 목표","관찰 가능한 승차와 통과 운행기록을 비교해 추가 확인이 필요한 정류장을 선정했다. 실제 공급 부족을 확정하기 전에 현장 확인 순서를 정하는 것이 목적이다."),
("개인 기여","방세민은 심야 파트의 후보 선정 방법론을 설계하고 주간·심야 자료에 적용했다. 가설 2의 발표자료와 대본을 작성하고 지표 선정 이유를 설명했다. 팀원은 심야 탐색 분석과 시각화, 코드 통합 및 실행 흐름을 맡았다."),
("결과","검토 가능한 10,547곳에서 두 가지 이상 기준을 충족한 353곳을 선정했다. 재계산한 정류장 ID 전체가 저장된 결과와 일치했다. 자치구 우선순위에서는 강북·관악·마포가 8개 조건 모두 상위 5위권에 남았다.")]),
("서로 다른 자료를 분리한 이유","02   /   관측 단위와 데이터 구조",[
("공통 데이터","전체 버스의 2025년 정제본은 월 × 시간 × 노선 × 정류장 단위 10,221,000행이다. 승차·하차·운행기록과 자치구를 연결했다. 23시와 0~4시의 6개 시간 구간만 사용했다."),
("분석용 결합","9월 1일에는 각 팀이 먼저 분석 단위와 가설을 정하자고 제안했다. 9월 2일에는 파일 경로를 바꾸면 생활인구와 경계를 다시 결합하고 품질을 확인할 수 있도록 코드를 작성했다. 자치구별 맥락과 노선·정류장 분석의 입력을 나눴다."),
("별도 N버스 자료","서울심야버스 유형을 추출한 25,223행은 14개 노선의 시간·지역별 배분을 설명한다. 전체 버스에서 N노선을 추출한 값과 연간 승차가 7,616건 차이 난다. 자료의 차이를 확인하기 전 두 모집단의 분모를 섞지 않는다."),
("자료 출처","서울 열린데이터광장의 정류장별 시간대 승하차, 운행기록, 노선·정류장 기준정보와 생활인구를 활용한 팀 결합본이 입력이다. 원본 CSV에는 시간별 열이 가로로 배치돼 있다. 정제본에서는 시간별로 행을 나눠 월 단위로 읽었다.")]),
("품질검사와 분모의 선택","03   /   전처리 및 집계",[
("중복 판정","월·시간·노선 ID·정류장 ID·자치구·승차·하차·운행 수가 같은 기록을 월 전체에서 한 번만 남겼다. 정류장 기준정보는 ID 유일성을 확인한 뒤 연결했다. 심야 2,555,250행 중 중복 11,461행을 제거했고 필수값 결측이나 음수로 빠진 행은 없었다."),
("발표 수치의 범위","24시간 자료를 30만 행씩 나눠 내부 중복만 세면 17,042행이다. 월 전체에서 제거하면 17,046행이다. 승차 양수·운행 0은 제거 전 3,877행에서 제거 후 3,876행이 된다. 심야 집계는 별도다."),
("비율 계산","심야에서 승차 양수·운행 0인 2,869행의 승차 14,033건은 수요 현황에 남기고 후보 계산에서 제외했다. 운행이 0인 정류장의 비율을 0으로 채우지 않았다."),
("기간 보정","9월 4일 월 누계의 단위가 지나치게 커지는 문제를 발견했다. 관측한 달의 달력일수를 더한 뒤 승차 합계와 운행 합계를 각각 나눴다. 회당 승차는 승차 합계 / 운행 합계다. 달력일수는 실제 운행일수와 다를 수 있다.")]),
("후보를 고르는 세 가지 기준","04   /   정류장 단위 알고리즘",[
("A   동시 조건","일평균 승차 12.377건 이상, 일평균 운행 5.033건 이하, 회당 승차 0.5535건 이상이다. 각각 승차 Q75, 운행 Q25, 회당 승차 Q75에 해당한다. 실제 계산은 반올림 전 값을 사용했다."),
("B   순위 종합","일평균 승차의 백분위와 1에서 운행 백분위를 뺀 값, 회당 승차 백분위를 합산했다. 동점에는 평균 순위를 부여했다. 합산 점수의 95백분위인 2.2041 이상을 선택했다."),
("C   분포 보정","일평균 승차와 운행에 log1p를 적용하고 각각 평균을 빼 모집단 표준편차로 나눴다. 승차 표준점수에서 운행 표준점수를 뺀 값의 95백분위인 1.1547 이상을 선택했다."),
("결합 규칙","A는 34곳, B와 C는 각각 528곳이다. B와 C가 겹친 353곳에 A의 34곳이 모두 포함됐다. 세 기준 중 두 개 이상을 만족한 353곳을 점검 대상으로 남겼다. 같은 입력을 공유하므로 독립적인 근거 세 개로 해석하지 않는다.")]),
("원본 코드와 재계산 결과","05   /   구현 및 검증",[
("코드 대응","개인 방법론과 연결되는 심야 최종 분석 노트북의 29·45셀, 팀 통합 노트북의 7·9·52·57·60·69~70셀을 대조했다. 아래 발췌는 통합 52셀의 순위 계산이다. 팀 통합 코드 전체를 개인 작업으로 귀속하지 않는다."),
("검증 방식","원본의 정제 Parquet을 월별로 읽어 정류장 ID별로 다시 집계했다. 재현용 코드는 입력 검증, 중복 처리, 후보 선정, 월별 변동, 자치구 순위 계산을 분리한다. 원본 노트북의 저장 결과를 덮어쓰지 않았다."),
("대조 결과","재계산한 후보 집합은 저장된 353개 정류장 ID와 일치했다. 자치구 25곳의 8개 조건별 순위도 일치했다. 기존 통합 실행 기록에는 새 커널에서 코드 57셀을 실행하고 CSV 25개가 일치한 결과가 남아 있다.")]),
("조건을 바꿔도 결과가 남는가","06   /   민감도 분석",[
("월별 변동","월별 회당 승차의 유효값이 6개 이상이면 표본 표준편차를 평균으로 나눠 변동계수 CV를 구했다. 평균이 0이면 계산하지 않았다. 후보의 CV 중앙값은 0.2911이다. 실제 배차 간격의 변동이나 신뢰구간을 나타내지 않는다."),
("의심 월 제외","운행합계가 월 중앙값의 80% 미만인 1월과 12월을 제외해 기준을 다시 계산했다. 후보 350곳 중 기존과 공통인 곳은 346곳이다. 교집합 346을 합집합 357로 나눈 Jaccard 유사도는 0.9692다."),
("자치구 점수","후보 비율, 후보 B점수 중앙값, 후보 일평균 승차 합계, 낮은 회당 승차 CV 중앙값의 백분위에 30·30·20·20%를 적용했다. 후보 비율의 분모는 후보용 집계에 남은 정류장 수다."),
("8개 조건","기본과 후보 비율 가중치 ±5·10%p, CV 제외, 생활인구 반영, 의심 월 제외를 비교했다. 가중치 변경분은 CV에서 조정했다. 기본 5위 동점으로 6곳이 상위권에 들었다. 강북·관악·마포는 모든 조건에서 유지됐다.")]),
("운영 판단을 위한 후속 검증","07   /   해석 한계와 제안",[
("지역 맥락","전체 버스에서 생활인구 천 명당 일평균 승차의 자치구 중앙값은 16.457건이었다. 생활인구는 체류 규모를 나타내며, 미탑승 수요는 관측하지 못한다. 전체 버스는 월·시간 단순평균, N버스는 월별 심야 평균에 일수 가중치를 적용했다."),
("운행 이력 확인","우선 후보를 실제 도착·출발 시각과 대조해 배차 간격과 막차 공백을 점검한다. 예정 시각과 실제 시각의 차이, 결행, 차내 혼잡 및 미탑승을 별도로 기록한다. 이후에야 증편이나 배차 조정의 필요성을 판단할 수 있다."),
("협업과 전달","9월 7일에는 주간과 심야 팀의 분석을 하나의 기준으로 강제하기보다 각각의 질문을 살려 연결하자고 제안했다. 9월 8일에 대본과 방법론 설명을 만들고 9월 9일에는 표현과 시각화 배치를 통일한 참고본을 공유했다. 9월 10일 피드백을 통해 핵심 메시지를 더 일찍 선별할 필요성을 확인했다."),
("공개 범위","원자료와 팀 코드는 공개 권한을 별도로 확인한다. 지도는 경계 자료의 출처와 이용 조건이 확정되기 전까지 제외했다. 이 보고서는 운영 효과를 측정한 결과를 포함하지 않는다.")])]


def report(out):
    d=pdf.open()
    details=[
        ("분석 범위","2025년 1~12월  /  심야 23:00–04:59  /  정류장 단위"),
        ("공간 결합","초기 결합 코드에서 정류장 좌표의 자치구 경계를 판정하고 월·시간·자치구 단위로 집계했다. 최종 심야 분석은 정류장 ID로 자치구 기준정보를 연결했다."),
        ("품질 확인","1월과 12월에는 행 수와 시간대 수가 유지됐지만 운행합계가 낮았다. 기록 누락인지 실제 운행 감소인지 구분할 수 없어 기본 분석에 포함하고 제외 조건도 확인했다."),
        ("단일 지표 비교","승차와 회당 승차의 상위 5%는 각각 528곳이지만 공통 정류장은 245곳이다. 두 지표만으로도 우선 대상이 달라진다는 점을 재계산으로 확인했다."),
        ("재현 범위","후보 산식과 순위는 재현했다. 공식 원천에서 결합 자료를 다시 만드는 절차는 자료별 이용 조건과 키 매핑 확인이 필요하다."),
        ("조건별 순위","강북·관악·마포는 8회, 광진은 7회, 용산은 5회, 강서는 4회 상위 5위권에 남았다. 조건에 따라 순위가 바뀌는 지역도 점검 대상에 포함했다."),
        ("출처","서울 열린데이터광장  /  서울시 버스노선별 정류장별 시간대별 승하차 인원 정보. 생활인구 출처: 서울특별시·KT, 서울시 통신데이터.")]
    for i,(title,sub,sections) in enumerate(REPORT,1):
        p=Page(d,595,842)
        p.rect(0,0,595,12,NAVY)
        p.text(39,38,"SEOUL   /   NIGHT BUS   +   "+sub,12,RUST,True)
        p.text(39,70,title,26,NAVY,True,515)
        p.line(39,125,556,125,SLATE,1.4)
        y=153
        for j,(tag,body) in enumerate(sections):
            p.text(39,y,tag,15,TEAL,True)
            y=p.text(39,y+30,body,12.5,SLATE,False,515,gap=1.64)+23
            if i==5 and j==0:
                p.rect(39,y,517,116,NAVY)
                for k,line in enumerate(CODE[1:]):
                    p.text(51,y+10+k*16,line,10.5,WHITE if k<5 else CYAN)
                y+=140
        assert y<648,(i,y)
        p.line(39,650,556,650,AMBER,2)
        label,detail=details[i-1]
        p.text(39,670,label,14,RUST,True)
        p.text(39,701,detail,12,SLATE,False,515,gap=1.6)
        p.line(39,788,556,788,PALE)
        p.text(39,802,"방세민   /   서울 심야버스   ·   기술 분석보고서",10,GRAY)
        p.text(470,802,f"{i:02d} / 07",10,GRAY,True,86,"right")
    finish(d,out,"analysis-report")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,default=Path(__file__).resolve().parent)
    parser.add_argument("--personal",type=Path,default=Path(__file__).with_name("personal-presentation.pdf"))
    args=parser.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory() as tmp:
        fonts(tmp)
        team(args.out)
        approved=args.personal.read_bytes()
        if hashlib.sha256(approved).hexdigest()!=APPROVED:
            raise ValueError("승인된 7장 개인 발표 PDF를 지정하세요.")
        (args.out/"personal-presentation.pdf").write_bytes(approved)
        report(args.out)


if __name__=="__main__":
    main()
