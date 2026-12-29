"""Original miniature seascapes used only when the local collection has no scan."""
import html
import random
import textwrap

SKIES = (
    ('#245487','#ff9d66','#9e5049','#632e41','#15314b'),
    ('#05294b','#61d8ca','#287f8a','#104768','#092339'),
    ('#302657','#ee929e','#955478','#523651','#181f36'),
    ('#9a4845','#fadc91','#d29251','#96534a','#352837'),
    ('#152841','#699dc2','#365987','#283963','#141d36'),
)
INK = {'red':'#a03632','green':'#1a634d','blue':'#225490','yellow':'#966115','purple':'#663577','black':'#242338'}


def scene(number):
    r=random.Random(number)
    high,low,far,mid,dark=r.choice(SKIES)
    x,y=r.randint(59,241),r.randint(79,128)
    parts=[f'''<defs>
      <linearGradient id="sky" x2="0" y2="1"><stop stop-color="{high}"/><stop offset="1" stop-color="{low}"/></linearGradient>
      <linearGradient id="water" x2="0" y2="1"><stop stop-color="{mid}"/><stop offset="1" stop-color="{dark}"/></linearGradient>
      <clipPath id="frame"><rect x="11" y="11" width="278" height="259" rx="11"/></clipPath>
      </defs><g clip-path="url(#frame)"><rect width="300" height="188" fill="url(#sky)"/>
      <circle cx="{x}" cy="{y}" r="48" fill="#ffe9b5" opacity=".16"/>
      <circle cx="{x}" cy="{y}" r="37" fill="#ffefbd"/>''']
    for _ in range(25):
        parts.append(f'<circle cx="{r.randrange(300)}" cy="{r.randrange(100)}" r="{r.choice([.4,.7,1])}" fill="ivory"/>')
    for _ in range(8):
        cx,cy=r.randrange(300),r.randrange(60,150)
        parts.append(f'<path d="M{cx-67} {cy}q25 -3 42 -5q11 -9 30 0l49 5Z" fill="#fff5ca" opacity=".42"/>')
    for color,base in [(far,120),(mid,140),(dark,158)]:
        height=[r.randrange(base-30,base+20) for _ in range(12)]
        parts.append(f'<polygon fill="{color}" points="0,190 '+ ' '.join(f'{i*28},{h}' for i,h in enumerate(height))+' 300,190"/>')
    parts.append('<rect y="184" width="300" height="86" fill="url(#water)"/>')
    for _ in range(100):
        cx,cy=r.randrange(300),r.randrange(184,268)
        light=abs(cx-x)<(cy-170)*.7
        parts.append(f'<path d="M{cx} {cy}h{r.randint(3,32)}" stroke="#ffe7ab" opacity="{.6 if light else .22}" stroke-width="{r.choice([.6,1,1.7])}"/>')
    # A headland, a different waterfront silhouette and a ship on every horizon.
    flip=x<150
    parts.append('<g'+(' transform="translate(300 0) scale(-1 1)"' if flip else '')+f' fill="{dark}">')
    parts.append('<path d="M0 133L34 142L62 171L117 201L85 206L0 208Z"/>')
    if number.startswith('ST37'):
        for i in range(6):
            a=6+i*15
            h=r.randrange(84,135)+i*5
            parts.append(f'<path d="M{a} 185V{h}q8 -20 16 0V185Z"/><path d="M{a+7} {h-6}v-13" stroke="{dark}" stroke-width="2"/>')
            for b in range(h+7,164,11):
                parts.append(f'<rect x="{a+4}" y="{b}" width="3" height="5" fill="#ffd585"/>')
    else:
        parts.append(f'''<path d="M35 156L43 79H64L70 166Z"/><path fill="{low}" d="M43 82H63L66 112L40 96Z"/>
          <path d="M39 79V60L53 44L68 60V79ZM33 77H74V83H33Z"/>
          <path d="M44 63H63V74H44Z" fill="#fff6b8"/><path d="M63 63L240 31V89L63 74Z" fill="#fff6b8" opacity=".23"/>''')
    offset=r.randrange(125,211)
    parts.append(f'''<g transform="translate({offset} {r.randrange(200,237)}) scale({r.uniform(.62,1.12):.2f})">
      <path d="M-54 -6L43 -2L58 -11L39 10H-35Z"/><path d="M-6 1V-111M20 -2V-81" stroke="{dark}" stroke-width="4"/>
      <path d="M-9 -99Q-12 -52 -58 -18Q-27 -8 -9 -17ZM-1 -89Q22 -61 14 -18L-1 -16ZM24 -70Q26 -44 54 -20L24 -11Z" fill="#ffedc4"/>
      <path d="M-6 -111l-28 7 28 5Z" fill="#d94f39"/><path d="M-48 10Q0 17 62 8" stroke="#fff2c3" fill="none"/></g>''')
    for _ in range(4):
        parts.append(f'<path d="M{r.randrange(92,266)} {r.randrange(49,100)}q6 -2 10 5q4 -7 11 -6q-8 2 -11 10Z"/>')
    return ''.join(parts)+'</g></g>'


def face(number, record):
    colors=[INK.get(color.lower(),'#24516a') for color in record.get('colors',[])] or ['#24516a']
    def label(x,y,value,size=16,fill='#fff1d1',weight='normal'):
        return (f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}" font-weight="{weight}"'
                f' text-anchor="middle">{html.escape(str(value))}</text>')
    title=record.get('name') or number
    lines=textwrap.wrap(title,width=23)[:3]
    printed=('cost','life','power','counter') if record.get('category')=='character' else ('cost','life','power')  # only a Character prints a Counter
    stats=[(k,record[k]) for k in printed if record.get(k) is not None]
    image=('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 407" font-family="Georgia,serif">'
           '<rect width="300" height="407" rx="15" fill="#071c2b"/>'+scene(number)+
           '<rect x="7" y="7" width="286" height="393" rx="12" fill="none" stroke="#f1cb86" stroke-width="2"/>'
           f'<path d="M11 242H289V275H11Z" fill="{colors[0]}"/><path d="M152 242H289V275H141Z" fill="{colors[-1]}"/>'
           '<path d="M11 242H289M11 275H289M25 345H275" stroke="#f1cb86"/>'
           +label(78,264,number,16,weight='bold')+label(216,264,record.get('category','').upper(),14,weight='bold'))
    for i,line in enumerate(lines):
        image+=label(150,316+(i-(len(lines)-1)/2)*20,line,18,weight='bold')
    for i,(key,value) in enumerate(stats):
        x=round(18+(i+.5)*264/len(stats))
        image+=label(x,362,key.upper(),11,'#f1cb86')+label(x,386,value,21,weight='bold')
    return (image+'</svg>').encode()


# Twelve plain emblems for the reading face, drawn around 0,0 in a box about 110 wide and 90 high.
EMBLEMS = (
    '<path d="M-54 22H54L38 42H-38ZM-4 18V-46H4V18ZM8 -42Q44 -14 40 12H8ZM-8 -34Q-38 -8 -36 12H-8Z"/>',
    '<path d="M-16 42L-9 -22H9L16 42ZM-13 -26H13V-32H-13ZM-9 -34V-46H9V-34ZM16 -44L58 -56V-24L16 -36ZM-16 -44L-58 -56V-24L-16 -36Z"/>',
    '<path d="M-5 -24H5V28Q26 26 32 8L22 10L38 -10L48 14L40 12Q34 42 0 44Q-34 42 -40 12L-48 14L-38 -10L-22 10L-32 8Q-26 26 -5 28ZM-22 -18H22V-10H-22Z"/><circle cy="-34" r="9" fill="none" stroke="currentColor" stroke-width="6"/>',
    '<path d="M0 -48L10 -10L48 0L10 10L0 48L-10 10L-48 0L-10 -10Z"/><circle r="30" fill="none" stroke="currentColor" stroke-width="3"/>',
    '<path d="M-46 38L30 -42L40 -46L38 -34L-38 44ZM46 38L-30 -42L-40 -46L-38 -34L38 44ZM-50 20L-26 44L-32 48L-56 26ZM50 20L26 44L32 48L56 26Z"/>',
    '<path d="M-60 42Q0 18 60 42ZM-4 32Q-2 0 10 -22L16 -18Q8 4 8 32ZM12 -22Q-14 -44 -34 -18Q-10 -30 12 -20Q34 -50 52 -16Q32 -32 12 -20Q20 4 2 12Q12 -4 12 -20Z"/>',
    '<path d="M-58 2Q-34 -34 10 -28Q38 -24 42 -2Q56 -4 60 -24Q68 2 46 14Q30 36 -14 32Q-50 28 -58 2Z"/><circle cx="-36" cy="0" r="4" fill="#fff3d2"/><path d="M-20 -34Q-30 -50 -40 -44M-20 -34Q-14 -52 -4 -46" fill="none" stroke="currentColor" stroke-width="4"/>',
    '<path d="M-30 -38Q0 -48 30 -38Q42 0 30 38Q0 48 -30 38Q-42 0 -30 -38Z"/><path d="M-36 -18H36M-36 18H36" stroke="#fff3d2" stroke-width="5"/>',
    '<path d="M-56 18L16 -30L26 -14L-46 32ZM20 -36L44 -50L58 -26L32 -12Z"/>',
    '<path d="M-44 -4A22 22 0 0 1 -16 -32A28 28 0 0 1 34 -26A20 20 0 0 1 44 6H-40ZM4 8L-16 28H-4L-14 48L20 20H6L16 8Z"/>',
    '<path d="M-32 44V-46H-25V44ZM-22 -42Q0 -54 20 -40T54 -40V6Q36 18 18 6T-22 4Z"/>',
    '<path d="M-44 -4H44V38H-44ZM-44 -10Q-44 -38 -18 -38H18Q44 -38 44 -10ZM-9 -14H9V10H-9Z"/>',
)


def reading(number, record):
    """A face made to be read at the size of the board: name, cost and power first, then the effect, over a plain emblem."""
    r=random.Random(number)
    colors=[INK.get(color.lower(),'#24516a') for color in record.get('colors',[])] or ['#24516a']
    high,low,_,mid,_=r.choice(SKIES)
    def label(x,y,value,size:float=16,fill='#fff6e0',anchor='middle',weight='bold',family='system-ui,sans-serif'):
        return (f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}" font-weight="{weight}" font-family="{family}"'
                f' text-anchor="{anchor}">{html.escape(str(value))}</text>')
    top=('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 407"><defs><linearGradient id="sky" x2="0" y2="1">'
         f'<stop stop-color="{high}"/><stop offset="1" stop-color="{low}"/></linearGradient></defs>'
         '<rect width="300" height="407" rx="15" fill="#071c2b"/>')
    edge='<rect x="5" y="5" width="290" height="397" rx="12" fill="none" stroke="#f1cb86" stroke-width="3"/></svg>'
    if number=='DON':
        return (top+'<rect x="8" y="8" width="284" height="391" rx="10" fill="#e8b564"/>'
                +label(150,200,'DON!!',84,'#281908',family='Georgia,serif')+label(150,262,'+1000',46,'#281908')+edge).encode()
    leader=record.get('category')=='leader'
    corner=record.get('life') if leader else record.get('cost')
    # The colors stand in the head, two of them side by side.
    image=top+(f'<path d="M8 60V20Q8 8 20 8H280Q292 8 292 20V60Z" fill="{colors[0]}"/>'
               +(f'<path d="M160 60L176 8H280Q292 8 292 20V60Z" fill="{colors[-1]}"/>' if len(colors)>1 else ''))
    if corner is not None:
        image+='<circle cx="38" cy="35" r="22" fill="#071c2b" stroke="#fff6e0" stroke-width="2"/>'+label(38,45,corner,29)
    image+=label(70,29,('Life · ' if leader else '')+record.get('category','').title(),16,anchor='start')+label(70,49,number,15,anchor='start',weight='normal')
    if record.get('power') is not None:
        image+=label(284,46,record['power'],31,anchor='end')
    title=record.get('name') or number
    name=[title] if len(title)<21 else textwrap.wrap(title,width=22)[:2]
    size=min(31,round(500/max(map(len,name))))
    for i,line in enumerate(name):
        image+=label(150,96+(i-(len(name)-1)/2)*27,line,size,family='Georgia,serif')
    shade=INK.get((record.get('colors') or [''])[0].lower(),mid)
    image+=(f'<rect x="8" y="122" width="284" height="102" fill="url(#sky)"/><circle cx="{r.randint(60,240)}" cy="{r.randint(150,190)}" r="{r.randint(26,44)}" fill="#ffefbd" opacity=".55"/>'
            f'<g transform="translate({r.randint(110,190)} 174) scale({r.choice((1,-1))} 1)" fill="{shade}" color="{shade}" stroke="none">{r.choice(EMBLEMS)}</g>')
    words=' '.join(part for part in (record.get('effect'),record.get('trigger')) if part)
    lines=textwrap.wrap(words,width=41)
    shown=lines[:8]
    if len(lines)>8:
        shown[-1]=shown[-1][:38]+'…'
    for i,line in enumerate(shown):
        image+=label(18,246+i*16.5,line,13.2,anchor='start',weight='normal')
    foot=' / '.join(record.get('types',[]))
    image+=label(18,391,foot if len(foot)<27 else foot[:26]+'…',13,'#f1cb86','start','normal')
    if record.get('category')=='character' and record.get('counter'):
        image+=label(282,391,f"Counter +{record['counter']}",14,'#f1cb86','end')
    return (image+edge).encode()
