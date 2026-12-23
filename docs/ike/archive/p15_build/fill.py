import json,re,subprocess,sys
subprocess.check_call([sys.executable,'build/p15/usage.py'],stdout=subprocess.DEVNULL)
u=json.load(open('docs/ike/p15_usage.json')); m,a=u['main_session'],u['all']; man=lambda n:f"{n/1e4:.0f}만"; t=lambda n:f"{n:,}"
I=u['totals']['독립 세션 전체']
V={'{IND_N}':t(I['new_tokens']),'{IND_O}':t(I['output_tokens']),'{IND_C}':t(I['cache_read']),'{MAIN}':man(m['new_tokens']),'{MAIN_N}':t(m['new_tokens']),'{MAIN_O}':t(m['output_tokens']),'{MAIN_C}':t(m['cache_read']),'{ALL_N}':t(a['new_tokens']),'{ALL_O}':t(a['output_tokens']),'{ALL_C}':t(a['cache_read']),'{ALL}':man(a['new_tokens']),'{REPORT}':t(316910),'{SOUND_N}':t(m['new_tokens']-1290987-347573-119673-278950-316910),'{SOUND}':man(m['new_tokens']-2354093)}
for f in ('IKE_P15_USAGE_REPORT','IKE_P15_REPORT'):
    s=open(f'build/p15/{f}.tpl.md').read()
    for k,v in V.items(): s=s.replace(k,v)
    assert '{' not in s, re.findall(r'\{[^}]*\}',s)
    open(f'docs/ike/{f}.md','w').write(s)
print(V)
