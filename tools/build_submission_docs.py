"""Build factual submission documentation from a verified cloud workspace snapshot.

Run with the bundled Python (reportlab + pypdfium2). No cloud jobs are submitted.
"""
from __future__ import annotations

import json
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'docs/06-submission'
SNAPSHOT = ROOT / 'data/derived/spatial-workspace/yuelai-v1/verified-workspace.json'


def main():
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.platypus import (
        Flowable,
        Image,
        PageBreak,
        Paragraph,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )
    if not SNAPSHOT.is_file():
        raise SystemExit('Create the verified cloud workspace snapshot first; no placeholder report is produced.')
    snapshot = json.loads(SNAPSHOT.read_text())
    if snapshot.get('status') != 'ready' or snapshot.get('calculation', {}).get('execution_location') != 'OGE':
        raise SystemExit('Only a verified cloud result can be included in the application document.')
    OUT.mkdir(parents=True, exist_ok=True)
    pdfmetrics.registerFont(UnicodeCIDFont('STSong-Light'))
    body = ParagraphStyle('SongBody', fontName='STSong-Light', fontSize=10.5, leading=17,
                          textColor=colors.HexColor('#253e35'), spaceAfter=8, wordWrap='CJK')
    heading = ParagraphStyle('SongHeading', parent=body, fontSize=16, leading=23, spaceBefore=8,
                             textColor=colors.HexColor('#194d3e'), spaceAfter=13)
    small = ParagraphStyle('SongSmall', parent=body, fontSize=8, leading=12, spaceAfter=0)
    title = ParagraphStyle('SongTitle', parent=heading, fontSize=25, leading=37, alignment=TA_CENTER)
    story = []
    markdown = ['# 禾灌智析：应用开发方案\n', '版本：2026-12-10 空间工作台\n']

    def p(text):
        story.append(Paragraph(escape(text), body)); markdown.append(text+'\n')

    def h(text, page=False):
        if page: story.append(PageBreak())
        story.append(Paragraph(escape(text), heading)); markdown.append('## '+text+'\n')

    def table(headers, rows, widths):
        cells = [[Paragraph(escape(str(c)), small) for c in r] for r in [headers]+rows]
        t = Table(cells, colWidths=widths, repeatRows=1, hAlign='LEFT')
        t.setStyle(TableStyle([
            ('BACKGROUND',(0,0),(-1,0),colors.HexColor('#e1eee6')),
            ('TEXTCOLOR',(0,0),(-1,-1),colors.HexColor('#253e35')),
            ('VALIGN',(0,0),(-1,-1),'TOP'),('GRID',(0,0),(-1,-1),.35,colors.HexColor('#c5d7cb')),
            ('LEFTPADDING',(0,0),(-1,-1),7),('RIGHTPADDING',(0,0),(-1,-1),7),
            ('TOPPADDING',(0,0),(-1,-1),7),('BOTTOMPADDING',(0,0),(-1,-1),7),
        ]));story.extend([t,Spacer(1,10)])
        markdown.append('| '+' | '.join(headers)+' |\n| '+' | '.join(['---']*len(headers))+' |\n')
        markdown.extend('| '+' | '.join(map(str,r))+' |\n' for r in rows)

    class Architecture(Flowable):
        def __init__(self):
            super().__init__()
            self.width = 480
            self.height = 150
        def draw(self):
            c = self.canv
            for x, main, lines in [
                (0,'OGE 平台',['Sentinel-2 影像与边界','原生提取、掩膜与分区统计','定额匹配、需水与关注分级']),
                (166,'业务服务与数据库',['统一授权、任务调度与续查','成果版本、反馈和空间资产','REST API 与同域结果转发']),
                (332,'Web 业务工作台',['地图叠加、分区与指标联动','定额调整、巡览与历史查询','专题结果与数据导出']),
            ]:
                c.setFillColor(colors.HexColor('#f2f7f1'));c.setStrokeColor(colors.HexColor('#9fbeab'))
                c.roundRect(x,12,148,128,8,fill=1,stroke=1)
                c.setFillColor(colors.HexColor('#194d3e'));c.setFont('STSong-Light',12);c.drawCentredString(x+74,119,main)
                c.setFont('STSong-Light',8.5)
                for i,line in enumerate(lines):c.drawCentredString(x+74,92-i*21,line)
            c.setStrokeColor(colors.HexColor('#194d3e'))
            for x in [148,314]:
                c.line(x,76,x+18,76);c.line(x+14,80,x+18,76);c.line(x+14,72,x+18,76)

    story.extend([Spacer(1,18*mm),Paragraph('禾灌智析',title),Paragraph('灌区种植监测与参考灌溉需水评估',title),Spacer(1,10*mm)])
    p('应用开发方案与运行说明 · 2026-12-10')
    p('面向灌区管理人员，以悦来灌区为实际样区，组织平台遥感计算、分区面积、参考需水、重点关注区域及反馈更新。')
    story.append(Architecture())
    p('系统以真实 OGE 结果作为业务输入。平台承担影像分析与需水分级，业务后台管理任务、参数、授权和版本，网页提供地图与业务交互。')

    h('一、应用场景与成果', page=True)
    p('管理人员通过已有样区和命名分析分区组织任务，无需自行下载影像。系统将种植范围提取结果转成分区面积、参考灌溉需水量、需水占比和关注等级，支持定额调整和版本回看。')
    p('示范影像为 OGE S2_MSIL2A 的 T51SUR_20250825T023611；处理坐标为 EPSG:32651，分析网格为 10 米。悦来分析边界及四个分析分区均有固定文件和来源记录。')
    rows=[]
    for f in snapshot['units']['features']:
        q=f['properties'];rows.append([q['name'],f"{q['candidate_area_mu']:,.2f}",f"{q['reference_demand_m3']:,.2f}",q['attention_level']])
    table(['分析分区','种植面积（亩）','参考需水（m3）','关注等级'],rows,[120,110,150,100])
    p('分析分区用于同一范围内的空间比较，其定义为规则网格与已保存边界相交。成果随对应影像、范围、阈值及云端任务号保存。')

    h('二、平台计算与业务流程', page=True)
    table(['环节','执行位置','输入与输出'],[
        ['种植范围提取','OGE','读取红光及近红外波段，计算 NDVI 与阈值掩膜，按边界裁剪。'],
        ['分区统计','OGE','分别统计全区及四分区正类、有效观测像元；校验分区与全区一致。'],
        ['参考需水与分级','OGE','匹配江苏省定额，换算面积并计算需水和组内占比，返回关注等级。'],
        ['任务与版本','业务后台','保存请求、任务号、状态和成果；续查原任务；反馈生成新版本。'],
        ['空间展示','Web','显示提取层、分析分区、指标与清单；支持透明度、选择和巡览。'],
    ],[100,70,310])
    p('参考灌溉需水量采用 W = A × M，其中 A 为亩，M 为 m3/亩。江苏省通南沿江平原区种植季定额包含 460、400、580、510 m3/亩四条记录。定额 ID、出处和资源版本保存在结果中。')
    p('需水占比达到 35%为高关注，达到20%为中关注，其余为低关注。规则、阈值和云端任务号随成果保存，管理人员可在同一组分析单元中比较。')
    p('修改定额或选定分析分区后，后台复用原像元统计，只调用云端业务计算。种植提取方法、影像或范围发生实质变化时，生成新的遥感成果及关联版本。')

    h('三、数据库设计', page=True)
    table(['物理表','主键/关联','用途'],[
        ['resource_heads','resource_type + resource_id','保存当前版本指针。'],
        ['analysis_task_draft_versions','draft_id + revision','保存任务范围、时期和配置快照。'],
        ['reference_area_versions','area_id + revision','参考范围、空间几何及来源版本。'],
        ['management_unit_versions','unit_id + revision','管理单元层级和空间边界。'],
        ['spatial_assets','asset_id','边界、遥感结果与其他空间文件登记。'],
        ['oge_assessment_versions','assessment_id + revision','不可变 OGE 业务成果快照，包括分区成果。'],
        ['operations','operation_id','持久化状态、请求、云端任务号和执行结果。'],
        ['audit_events','event_id','记录参数调整、成果保存与版本关系。'],
        ['irrigation_quota_definition_versions','quota_id + revision','业务定额定义及来源。'],
        ['irrigation_quota_assignment_versions','assignment_id + revision','管理单元、作物、阶段与有效期对应关系。'],
    ],[172,126,182])
    p('范围与参数采用显式版本引用。成果、版本指针与操作成功状态在同一事务保存；同一操作使用幂等编号，保存任务号后只续查该任务。PostGIS 负责空间几何校验及版本化空间资产存储。')

    h('四、WebService 接口', page=True)
    table(['业务接口','方法','功能'],[
        ['/api/v1/spatial-workspace/current','GET','读取分区成果、图层、指标、版本及当前操作。'],
        ['/api/v1/spatial-workspace/runs','POST','按定额和所选分析单元启动云端业务计算。'],
        ['/api/v1/spatial-workspace/mask','GET','转发平台原始掩膜，支持 Range，不进行本地栅格计算。'],
        ['/api/v1/oge/assessments/yuelai-v5','GET / PATCH','全范围成果读取和异步定额反馈。'],
        ['/api/v1/oge/assessments/yuelai-v5/versions','GET','读取全范围历史成果。'],
        ['/api/v1/openapi.json','GET','导出机器可读接口规范。'],
    ],[258,62,160])
    p('正式个人微服务清单另附，列出实际发布服务、端点、参数和返回格式。平台请求使用服务端 Authorization 与 appKey。令牌不作为普通用户网页表单字段，不写入公开交付材料。')
    p('业务错误使用结构化 HTTP 错误返回，既有成果保留；平台运行失败会结束对应操作并保留错误依据。后台重启或短时断线后续查已有任务号，不重新提交同一计算。')

    h('五、操作与部署', page=True)
    for line in [
        '1. 打开成果研判，进入悦来空间工作台，查看提取层和分区分布。',
        '2. 选择分析分区和种植季定额，启动分析；界面显示实际操作状态。',
        '3. 计算完成后，点击分区或清单，查看面积、参考需水及其占比。',
        '4. 使用分区巡览播放逐项查看结果，或调整提取层透明度与底图对照。',
        '5. 调整定额重新计算，回看历史版本，导出成果和计算依据。',
    ]:p(line)
    p('开发与部署采用前后端分离的 B/S 架构。Docker 应用监听 0.0.0.0:80，前端以相对路径构建。PostGIS 数据卷保存业务记录，私有鉴权缓存卷保留服务器续期授权。')
    p('部署者加载应用及数据库镜像，设置数据库连接与服务器 OGE 授权，再运行启动入口。Windows 使用 CMD/PowerShell，macOS/Linux 使用 shell。具体构建、加载和启动命令见交付 README。')
    p('同一刷新授权的后台实例共享私有缓存。首次部署完成后，普通用户直接访问网页；无需拥有 OGE 账号。源码包不携带部署账号、应用密钥及令牌。')

    h('六、实际运行与证据', page=True)
    calc=snapshot['calculation'];source=snapshot['source']
    table(['项目','实际记录'],[
        ['分区统计任务',source.get('source_process_id','')],
        ['需水分级任务',calc.get('process_id','')],
        ['需水服务',calc.get('service_name','')],
        ['规则版本',calc.get('rules_version','')],
        ['结果版本',str(snapshot['revision'])],
        ['种植面积合计（亩）',str(snapshot['metrics']['candidate_area_mu'])],
        ['参考需水合计（m3）',str(snapshot['metrics']['reference_demand_m3'])],
    ],[150,330])
    p('独立全范围运行已验证同一面积使用 460 与400 m3/亩定额时，云端分别返回51,625,110与44,891,400 m3，后台保存关联版本。分区工作台证据随原始平台文件及接口快照保存。')
    p('主要运行组件包括 Vue 3、OpenLayers、Apache ECharts、FastAPI、SQLAlchemy 和 PostGIS。参考上游地图动画与图层交互方式，业务数据来自本项目保存的真实 OGE 任务。开源引用及许可索引另附。')
    p('当前应用以悦来固定影像和种植季为已接通场景。工作台的巡览动画展示真实分析分区和结果，不合成作物生长数据。')

    screenshot = ROOT / 'outputs/qa/spatial-workspace/results-desktop-final.png'
    if screenshot.is_file():
        h('七、实际应用界面', page=True)
        from PIL import Image as PILImage
        with PILImage.open(screenshot) as picture:
            width, height = picture.size
        story.append(Image(str(screenshot), width=480, height=480 * height / width))
        p('真实页面展示 OGE 种植掩膜、四个分析分区、参考需水和关注清单。巡览、透明度、定额变更、历史版本及导出已按真实接口进行操作验证。')

    def footer(c, doc):
        c.setFont('STSong-Light',8);c.setFillColor(colors.HexColor('#5c7567'))
        c.drawString(22*mm,14*mm,'禾灌智析 · 应用开发方案');c.drawRightString(188*mm,14*mm,f'{doc.page}')
    pdf=OUT/'应用开发方案.pdf'
    SimpleDocTemplate(str(pdf),pagesize=(210*mm,297*mm),rightMargin=20*mm,leftMargin=20*mm,
                      topMargin=20*mm,bottomMargin=22*mm,title='禾灌智析应用开发方案',author='禾灌智析团队').build(story,onFirstPage=footer,onLaterPages=footer)
    (OUT/'应用开发方案.md').write_text('\n'.join(markdown),encoding='utf-8')
    from pypdfium2 import PdfDocument
    rendered=ROOT/'outputs/submission-preview';rendered.mkdir(parents=True,exist_ok=True)
    doc=PdfDocument(str(pdf))
    for i,page in enumerate(doc):page.render(scale=1.2).to_pil().save(rendered/f'page-{i+1}.png')
    print(json.dumps({'pdf':str(pdf),'pages':len(doc),'render_directory':str(rendered)},ensure_ascii=False))


if __name__=='__main__':main()
