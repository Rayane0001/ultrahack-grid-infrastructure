import subprocess, json, re, os, tempfile
HERE=os.path.dirname(os.path.abspath(__file__))+'/'
from concurrent.futures import ThreadPoolExecutor
T=HERE+'txt/'; OUT=HERE+'out/'
CONS={ # decision: (label, report file, {party: letter file})
 'B2748':('LFC block operational agreement v6 (2023)','B2726__bijlage_4a.txt',{'FEBEG':'B2748__FEBEG.txt','Febeliec':'B2726__bijlage_4c.txt'}),
 'B2755':('T&C BSP mFRR and balancing rules (Oct 2023)','B2755__202310_mFRR_Consultation_report.txt',{'FEBEG':'B2755__FEBEG_CONS_ELIA_TandC_BSP_mFFR_and_Balancing_Rules.txt','Febeliec':'B2755__Febeliec_answer_Elia_consultation_TandC_mFRR.txt','Centrica':'B2755__Centrica_Response_Elia_Consultation_T_C_mFRR.txt'}),
 'B2992':('LFC block operational agreement v7 (2024)','B2992__ConsultationReport_vfinal_submission.txt',{'FEBEG':'B2992__FEBEG.txt','Febeliec':'B2992__FEBELIEC.txt','Fluvius':'B2992__FLUVIUS.txt','ABOUSCO':'B2992__ABOUSCO.txt'}),
 'B3018':('T&C outage planning agent (2025)','B3018__Consultation_report_on_the_public_consultation_on_the_T_C_OP.txt',{'FEBEG':'B3018__FEBEG.txt','Febeliec':'B3018__Febeliec.txt','BOP':'B3018__BOP.txt'}),
 'B3023':('T&C scheduling agent (2025)','B3023__Consultation_report_Elia.txt',{'FEBEG':'B3023__FEBEG.txt','Febeliec':'B3023__FEBLIEC.txt','BOP':'B3023__BOP.txt','Yuso':'B3023__YUSO.txt'}),
 'B3047':('Balancing rules (2025)','B3047__ENG_Final_consultation_report.txt',{'FEBEG':'B3047__FEBEG.txt','Febeliec':'B3047__FEBELIEC.txt','Yuso':'B3047__YUSO.txt'}),
 'B3143':('T&C BRP (Oct 2025)','B3143__20251128_TC_BRP_PCReport_clean.txt',{'FEBEG':'B3143__251003_FEBEG_CONS_ELIA_T_C_BRP.txt','Febeliec':'B3143__Febeliec_answer_to_the_Elia_public_consultation.txt'}),
}
def read(f): return open(T+f,errors='ignore').read()
def ask(name, prompt, system="You are a careful analyst. Output only what is asked.", timeout=600):
    path=OUT+name+'.txt'
    if os.path.exists(path) and os.path.getsize(path)>2: return open(path).read()
    r=subprocess.run(['claude','-p','--model','opus','--setting-sources','project','--strict-mcp-config','--no-session-persistence','--tools','','--system-prompt',system],
        input=prompt,capture_output=True,text=True,timeout=timeout,cwd=tempfile.mkdtemp())
    open(path,'w').write(r.stdout)
    return r.stdout
def js(s):
    s=re.sub(r'^```(?:json)?|```$','',s.strip(),flags=re.M).strip()
    a=min([i for i in (s.find('['),s.find('{')) if i>=0]); b=max(s.rfind(']'),s.rfind('}'))
    return json.loads(s[a:b+1])
def many(jobs, workers=8):
    with ThreadPoolExecutor(workers) as ex: return list(ex.map(lambda j: ask(*j), jobs))
