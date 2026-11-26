"""Small original text-only starting catalog; no reference-project assets."""

_ENTRIES = {
    "pose": (("sitting", "自然坐姿", "自然坐姿，身体放松"), ("standing", "自然站姿", "自然站姿，身体放松")),
    "clothes": (("casual", "休闲服", "简洁舒适的休闲服装"), ("formal", "正式服装", "整洁的正式服装")),
    "portrait": (("soft-light", "柔光人像", "柔和自然光的人像"), ("environmental", "环境人像", "人物与环境共同叙事")),
    "style": (("pencil", "铅笔手绘", "细腻的铅笔线条与纸张肌理"), ("watercolor", "水彩", "透明水彩笔触与柔和色彩")),
    "color": (("warm", "暖色", "温暖的黄色与橙色色调"), ("cool", "冷色", "清爽的蓝绿色调")),
    "layout": (("center", "居中构图", "主体居中，四周留有呼吸空间"), ("left", "主体居左", "主体位于左侧，右侧保留留白")),
}

# Hand-authored text presets. Append to the original entries so their IDs and
# ordering remain stable; sceneStyle continues to share the style vocabulary.
_ENTRIES = {
    **_ENTRIES,
    "pose": _ENTRIES["pose"] + (
        ("walking", "从容行走", "人物迈步向前，手臂自然摆动"),
        ("look-back", "侧身回望", "人物身体侧向一边，轻轻回头看向镜头"),
        ("leaning", "倚靠站立", "人物轻靠墙面，重心落在一侧腿上"),
        ("reading", "低头阅读", "人物双手拿书，低头专注阅读"),
        ("seated-side", "侧坐交谈", "人物侧坐在椅子上，双手轻放膝间"),
        ("stretch", "舒展手臂", "人物站立并向上舒展双臂，姿态放松"),
        ("hands-pocket", "双手插袋", "人物双手插入口袋，肩膀自然下沉"),
        ("kneeling", "半跪观察", "人物单膝着地，身体微微前倾观察地面"),
    ),
    "clothes": _ENTRIES["clothes"] + (
        ("linen", "亚麻衬衫", "宽松亚麻衬衫搭配自然垂坠的长裤"),
        ("knitwear", "针织叠穿", "柔软针织开衫叠穿素色上衣"),
        ("raincoat", "轻便雨衣", "带兜帽的轻便雨衣搭配防水短靴"),
        ("workwear", "实用工装", "多口袋工装外套搭配耐磨长裤"),
        ("summer-dress", "轻盈长裙", "简洁的无袖长裙，裙摆自然垂落"),
        ("sport", "运动套装", "透气运动上衣搭配活动自如的长裤"),
        ("winter-coat", "冬日大衣", "长款羊毛大衣搭配围巾与手套"),
        ("denim", "牛仔叠搭", "牛仔外套搭配纯色T恤与直筒裤"),
    ),
    "portrait": _ENTRIES["portrait"] + (
        ("window-light", "窗边人像", "窗边侧光照亮面部，背景柔和虚化"),
        ("backlit", "逆光人像", "逆光勾勒人物轮廓，面部保留柔和细节"),
        ("close-up", "面部特写", "面部近景，眼神清晰，背景简洁"),
        ("half-body", "半身肖像", "腰部以上半身肖像，姿态自然舒展"),
        ("profile", "侧面肖像", "人物侧面轮廓清晰，光线沿脸颊渐变"),
        ("candid", "自然抓拍", "捕捉人物不经意的神情与细小动作"),
        ("studio", "影棚肖像", "纯色背景配合宽阔柔光，突出人物神态"),
        ("silhouette", "剪影肖像", "明亮背景前呈现人物剪影与清晰轮廓"),
    ),
    "style": _ENTRIES["style"] + (
        ("gouache", "水粉画", "不透明水粉色块叠加，保留笔触边缘"),
        ("ink-wash", "水墨", "浓淡墨色与留白相结合，纸面质感明显"),
        ("paper-cut", "剪纸拼贴", "层叠彩纸形状与手工剪裁边缘"),
        ("woodcut", "木刻版画", "粗犷刻痕与有限色块构成版画质感"),
        ("pastel", "粉彩", "柔软粉彩颗粒与轻微晕染的边缘"),
        ("pixel", "像素画", "清晰像素网格和有限色板构成画面"),
        ("clay", "黏土模型", "手塑黏土表面与柔和立体光影"),
        ("line-art", "简洁线描", "干净流畅的线条勾勒形体，减少填色"),
    ),
    "color": _ENTRIES["color"] + (
        ("earth", "大地色", "陶土棕、沙米色与深橄榄绿的自然配色"),
        ("pastel", "柔粉色系", "低饱和粉、浅紫与奶油白的柔和配色"),
        ("monochrome", "黑白灰", "黑白灰层次构成克制的单色画面"),
        ("jewel", "宝石色", "祖母绿、蓝宝石蓝与深紫组成浓郁配色"),
        ("sunset", "落日色", "珊瑚橙、玫瑰粉与暮紫渐变"),
        ("forest", "森林色", "苔藓绿、树皮棕与雾灰搭配"),
        ("coastal", "海岸色", "海蓝、贝壳白与浅沙色的清透配色"),
        ("high-contrast", "高对比色", "深海军蓝与明亮柠檬黄形成鲜明对比"),
    ),
    "layout": _ENTRIES["layout"] + (
        ("right", "主体居右", "主体位于画面右侧，左侧保留宽阔留白"),
        ("rule-thirds", "三分法构图", "主体靠近三分线交点，背景保持平衡"),
        ("diagonal", "对角线构图", "沿画面对角线安排主体与引导元素"),
        ("symmetry", "对称构图", "主要元素沿中轴对称分布，形成稳定秩序"),
        ("foreground", "前景框景", "以前景枝叶或门框围合主体，增加空间层次"),
        ("wide-negative-space", "大面积留白", "主体占据画面一角，其余区域保留简洁留白"),
        ("overhead", "俯视平铺", "从正上方俯视排列物件，保持间距清晰"),
        ("leading-lines", "引导线构图", "利用道路或建筑线条将视线引向主体"),
    ),
}


def list_catalog(kind: str, query: str = "") -> list[dict]:
    search = query.strip().casefold()
    return [
        {"id": f"builtin:{kind}:{key}", "kind": kind, "name": name, "prompt": prompt,
         "source": "original-text", "referenceAvailable": False}
        for key, name, prompt in _ENTRIES["style" if kind == "sceneStyle" else kind]
        if not search or search in name.casefold() or search in prompt.casefold()
    ]
