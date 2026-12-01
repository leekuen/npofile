"""LK-142 整理清單：常用簡稱 → 統一編號（附出處）。

來源：近 5 年公開募款前 160 名＋媒體常見稱呼的組織，2026-12-01 逐筆查官網自稱、中文維基百科或主要媒體報導；
同一簡稱會指到好幾家、或找不到出處的不收（例：世展、兒福、生命線、癌症基金會、救助協會）。
由資料遷移 0041 寫入；之後要增刪請直接在後台組織頁的「別名」改。
"""

# (統編, 別名, 出處網址)
SEED = [
    # 財團法人中華民國佛教慈濟慈善事業基金會
    ('94800552', '慈濟', 'https://tzuchi-csr.org.tw/OrganizationalProfile.php'),
    ('94800552', '慈濟基金會', 'https://health.udn.com/health/story/5999/9493921'),
    # 財團法人台灣世界展望會
    ('04124664', '世展會', 'https://udn.com/news/story/7266/9640923'),
    ('04124664', '世界展望會', 'https://n.yam.com/Article/20220614124860'),
    # 財團法人創世社會福利基金會
    ('00969129', '創世', 'https://n.yam.com/Article/20240905388171'),
    ('00969129', '創世基金會', 'https://news.ltn.com.tw/news/life/breakingnews/5482452'),
    # 社團法人中華民國紅十字會
    ('03708802', '紅十字會', 'https://www.cna.com.tw/news/asoc/201609220384.aspx'),
    # 財團法人華山社會福利慈善事業基金會
    ('18488186', '華山基金會', 'https://news.pts.org.tw/article/414324'),
    # 財團法人台灣兒童暨家庭扶助基金會
    ('52628812', '家扶', 'https://news.pts.org.tw/article/490683'),
    ('52628812', '家扶基金會', 'https://www.ctee.com.tw/news/20241008701355-431208'),
    ('52628812', '家扶中心', 'https://cdj.sfaa.gov.tw/Journal/FileLoad?no=2195'),
    # 財團法人基督教芥菜種會
    ('04130379', '芥菜種會', 'https://www.mustard.org.tw/UpLoad/2022%E5%B9%B4%E5%A0%B1-%E8%8A%A5%E8%8F%9C%E7%B1%BD_20231215163039.pdf'),
    # 財團法人中國信託慈善基金會
    ('29249233', '中信慈善基金會', 'https://udn.com/news/story/7239/9592495'),
    # 天主教靈醫會醫療財團法人
    ('72880953', '羅東聖母醫院', 'https://udn.com/news/story/7266/9105562'),
    # 社團法人台灣動物緊急救援推廣協會
    ('45430504', '台灣動物緊急救援小組', 'https://www.setn.com/klist/25922'),
    ('45430504', '動物緊急救援小組', 'https://news.tvbs.com.tw/life/449323'),
    # 財團法人國際合作發展基金會
    ('97983365', '國合會', 'https://cna.com.tw/postwrite/eng/437991'),
    ('97983365', 'TaiwanICDF', 'https://cna.com.tw/postwrite/eng/432901'),
    # 財團法人門諾社會福利慈善事業基金會
    ('20009253', '門諾基金會', 'https://www.cna.com.tw/postwrite/chi/440471'),
    # 社團法人台灣一起夢想公益協會
    ('31894406', '一起夢想', 'https://udn.com/news/story/124586/8977467'),
    # 財團法人陽光社會福利基金會
    ('04180692', '陽光基金會', 'https://news.pts.org.tw/article/735831'),
    # 臺灣基督教門諾會醫療財團法人
    ('94607424', '門諾醫院', 'https://udn.com/news/story/7328/9560253'),
    ('94607424', '花蓮門諾醫院', 'https://udn.com/news/story/7328/9560253'),
    # 財團法人伊甸社會福利基金會
    ('05200169', '伊甸', 'https://www.thenewslens.com/feature/eden202302'),
    ('05200169', '伊甸基金會', 'https://cna.com.tw/postwrite/chi/438140'),
    # 社團法人中華社會福利聯合勸募協會
    ('77127505', '聯勸', 'https://www.unitedway.org.tw/'),
    ('77127505', '聯合勸募', 'https://n.yam.com/Article/20250724236505'),
    # 財團法人弘道老人福利基金會
    ('98179269', '弘道', 'https://udn.com/news/story/7325/9391319'),
    ('98179269', '弘道基金會', 'https://www.setn.com/klist/58768'),
    # 社團法人國際特赦組織台灣分會
    ('01033036', '國際特赦組織', 'https://www.amnesty.org/en/latest/news/2023/06/amnesty-internationals-secretary-general-to-visit-taiwan/'),
    ('01033036', 'Amnesty', 'https://www.thenewslens.com/author/amnestytaiwan'),
    # 財團法人人安社會福利慈善事業基金會
    ('14924068', '人安基金會', 'https://www.cna.com.tw/news/ahel/202401200019.aspx'),
    # 財團法人私立天主教中華聖母社會福利慈善事業基金會
    ('09017615', '中華聖母基金會', 'https://www.cna.com.tw/postwrite/chi/418129'),
    # 財團法人一粒麥子社會福利慈善事業基金會
    ('15744887', '一粒麥子基金會', 'https://udn.com/news/story/7266/9186235'),
    ('15744887', '一粒麥子', 'https://udn.com/news/story/7328/9648897'),
    # 東基醫療財團法人
    ('93506428', '台東基督教醫院', 'https://n.yam.com/Article/20240511403331'),
    ('93506428', '東基', 'https://www.cna.com.tw/news/aloc/202301190085.aspx'),
    # 財團法人報導者文化基金會
    ('42334269', '報導者', 'https://www.twreporter.org/about-us'),
    ('42334269', 'The Reporter', 'https://en.wikipedia.org/wiki/The_Reporter_(Taiwan)'),
    # 社團法人中華民國荒野保護協會
    ('92024922', '荒野', 'https://www.sow.org.tw/issue'),
    ('92024922', '荒野保護協會', 'https://www.sow.org.tw/download'),
    # 財團法人紙風車文教基金會
    ('74990029', '紙風車', 'https://www.cna.com.tw/news/aloc/202406160197.aspx'),
    ('74990029', '紙風車劇團', 'https://news.tvbs.com.tw/life/645127'),
    # 財團法人無國界醫生基金會
    ('75962339', '無國界醫生', 'https://www.msf.org/zh-hant/%E6%88%91%E5%80%91%E7%9A%84%E8%BA%AB%E5%88%86?gad_source=1'),
    ('75962339', 'MSF', 'https://taipeimsforg.foleon.com/tw-ar/ar-2023'),
    # 財團法人綠色和平基金會
    ('26324671', '綠色和平', 'https://www.greenpeace.org/taiwan/about/people/'),
    ('26324671', 'Greenpeace', 'https://www.greenpeace.org/taiwan/about/people/'),
    # 財團法人基督教瑪喜樂社會福利基金會
    ('26953328', '瑪喜樂基金會', 'https://www.nownews.com/news/3199051'),
    # 財團法人罕見疾病基金會
    ('19340872', '罕病基金會', 'https://udn.com/news/story/7266/9309268'),
    # 屏基醫療財團法人
    ('91110012', '屏東基督教醫院', 'https://udn.com/news/story/7327/9431456'),
    ('91110012', '屏基', 'https://www.cna.com.tw/news/aipl/202308030133.aspx'),
    # 財團法人瑪利亞社會福利基金會
    ('05557110', '瑪利亞基金會', 'https://udn.com/news/story/7325/9105014'),
    # 財團法人靖娟兒童安全文教基金會
    ('00974798', '靖娟基金會', 'https://news.ltn.com.tw/news/life/breakingnews/5337381'),
    # 財團法人喜憨兒社會福利基金會
    ('92070381', '喜憨兒基金會', 'https://en.wikipedia.com/wiki/Children_Are_Us_Foundation'),
    # 財團法人均一平台教育基金會
    ('72818419', '均一教育平台', 'https://blog.google/intl/zh-tw/company-news/outreach-initiatives/2019_03_googleorg/'),
    # 財團法人天主教善牧社會福利基金會
    ('01033182', '善牧', 'https://www.taiwannews.com.tw/zh/news/4189619'),
    ('01033182', '善牧基金會', 'https://www.taiwannews.com.tw/zh/news/3640501'),
    # 社團法人臺灣野灣野生動物保育協會
    ('81148165', '野灣', 'https://www.taiwannews.com.tw/zh/news/5097480'),
    # 新光醫療財團法人
    ('01055919', '新光醫院', 'https://udn.com/news/story/6656/9167333'),
    ('01055919', '新光吳火獅紀念醫院', 'https://www.nhi.gov.tw/ch/dl-100194-b2c9b5d8dafe408ea8c1787aef598c82-1.pdf'),
    # 社團法人中華安得烈慈善協會
    ('26328803', '安得烈食物銀行', 'https://newtalk.tw/news/view/2021-11-16/667429'),
    # 沙爾德聖保祿修女會醫療財團法人
    ('43610306', '聖保祿醫院', 'https://health.udn.com/health/story/6001/6698920'),
    # 財團法人羅慧夫顱顏基金會
    ('01024959', '顱顏基金會', 'https://nncf.org/family/clp/clp_intro'),
    # 財團法人博幼社會福利基金會
    ('14935826', '博幼', 'https://www.cw.com.tw/article/5077455'),
    ('14935826', '博幼基金會', 'https://www.gvm.com.tw/article/12673'),
    # 埔基醫療財團法人
    ('62301126', '埔里基督教醫院', 'https://udn.com/news/story/7266/9270347'),
    ('62301126', '埔基', 'https://www.cna.com.tw/news/ahel/202309080094.aspx'),
    # 財團法人看見・齊柏林基金會
    ('72954589', '看見齊柏林基金會', 'https://www.thenewslens.com/feature/chipolin-org/167592'),
    ('72954589', '齊柏林基金會', 'https://n.yam.com/Article/20240718875476'),
    # 財團法人心路社會福利基金會
    ('00968326', '心路基金會', 'https://syinlu.org.tw/donation/donate/project/245803'),
    # 財團法人中華民國兒童福利聯盟基金會
    ('01013257', '兒福聯盟', 'https://www.storm.mg/keyword/兒福聯盟'),
    ('01013257', '兒童福利聯盟', 'https://www.children.org.tw/news/news_detail/3086'),
    ('01013257', '兒盟', 'https://news.pts.org.tw/article/689818'),
    # 財團法人忠義社會福利事業基金會
    ('05200153', '忠義基金會', 'https://www.cna.com.tw/news/ahel/202505080243.aspx'),
    # 戴德森醫療財團法人
    ('66012007', '嘉義基督教醫院', 'https://zh.wikipedia.org/wiki/嘉義基督教醫院'),
    ('66012007', '嘉基', 'https://zh.wikipedia.org/wiki/嘉義基督教醫院'),
    # 社團法人台灣少年權益與福利促進聯盟
    ('99032503', '台少盟', 'https://zh.wikipedia.org/wiki/台灣少年權益與福利促進聯盟'),
    # 財團法人屏東縣私立畢嘉士社會福利基金會
    ('37635574', '畢嘉士基金會', 'https://bjorgaas.org.tw/'),
    # 財團法人現代婦女教育基金會
    ('76904597', '現代婦女基金會', 'https://www.38.org.tw/'),
    # 社團法人舊鞋救命國際基督關懷協會
    ('42201373', '舊鞋救命', 'https://zh.wikipedia.org/wiki/舊鞋救命'),
    ('42201373', 'Step30', 'https://zh.wikipedia.org/wiki/舊鞋救命'),
    # 財團法人勵馨社會福利事業基金會
    ('00968923', '勵馨', 'https://zh.wikipedia.org/wiki/勵馨基金會'),
    ('00968923', '勵馨基金會', 'https://zh.wikipedia.org/wiki/勵馨基金會'),
    # 恆基醫療財團法人
    ('20261946', '恆春基督教醫院', 'https://udn.com/news/story/7327/9353132'),
    ('20261946', '恆基', 'https://udn.com/news/story/7266/9300005'),
    # 財團法人中華民國兒童癌症基金會
    ('04140854', '兒癌基金會', 'https://health.tvbs.com.tw/cancer/334894'),
    # 財團法人為台灣而教教育基金會
    ('72700376', 'TFT', 'https://zh.wikipedia.org/wiki/為台灣而教'),
    ('72700376', 'Teach For Taiwan', 'https://zh.wikipedia.org/wiki/為台灣而教'),
    # 財團法人台北市失親兒福利基金會
    ('48925889', '失親兒基金會', 'https://www.orphan.org.tw/'),
    # 社團法人中華民國運動神經元疾病病友協會
    ('81582505', '漸凍人協會', 'https://www.mirrormedia.mg/external/healthnews_68907'),
    # 社團法人台灣同志諮詢熱線協會
    ('18037789', '同志熱線', 'https://www.cna.com.tw/news/ahel/202502200106.aspx'),
    # 財團法人人本教育文教基金會
    ('01009704', '人本', 'https://zh.wikipedia.org/wiki/人本教育基金會'),
    ('01009704', '人本基金會', 'https://udn.com/news/story/6898/7860935'),
    # 財團法人董氏基金會
    ('14104483', '董氏', 'https://zh.wikipedia.org/wiki/董氏基金會'),
    # 財團法人主婦聯盟環境保護基金會
    ('01009232', '主婦聯盟', 'https://www.huf.org.tw/about'),
    # 財團法人台北市婦女救援社會福利事業基金會
    ('00969916', '婦援會', 'https://news.pts.org.tw/article/519231'),
    # 財團法人「張老師」基金會
    ('01018680', '張老師', 'https://zh.wikipedia.org/wiki/張老師基金會'),
    ('01018680', '張老師基金會', 'https://zh.wikipedia.org/wiki/張老師基金會'),
    # 財團法人地球公民基金會
    ('26034595', '地球公民', 'https://zh.wikipedia.org/wiki/地球公民基金會'),
    # 社團法人台灣動物社會研究會
    ('17874983', '動社', 'https://www.east.org.tw/'),
    # 財團法人中華民國消費者文教基金會
    ('04139414', '消基會', 'https://zh.wikipedia.org/wiki/消費者文教基金會'),
    # 財團法人婦女新知基金會
    ('00968178', '婦女新知', 'https://zh.wikipedia.org/wiki/婦女新知基金會'),
    # 台北市台灣環境保護聯盟
    ('92025979', '環盟', 'https://zh.wikipedia.org/wiki/台灣環境保護聯盟'),
    ('92025979', '台灣環保聯盟', 'https://zh.wikipedia.org/wiki/台灣環境保護聯盟'),
    # 財團法人民間司法改革基金會
    ('20081965', '司改會', 'https://zh.wikipedia.org/wiki/民間司法改革基金會'),
    # 財團法人法律扶助基金會
    ('99624605', '法扶', 'https://zh.wikipedia.org/wiki/法律扶助基金會'),
    ('99624605', '法扶基金會', 'https://zh.wikipedia.org/wiki/法律扶助基金會'),
    ('99624605', '法扶會', 'https://zh.wikipedia.org/wiki/法律扶助基金會'),
    # 財團法人台灣早產兒基金會
    ('00979457', '早產兒基金會', 'https://mohw.gov.tw/cp-2704-81526-1.html'),
    # 社團法人中華民國智障者家長總會
    ('01013685', '智總', 'https://www.papmh.org.tw/'),
    # 社團法人中華民國身心障礙聯盟
    ('76941592', '殘盟', 'https://zh.wikipedia.org/wiki/中華民國身心障礙聯盟'),
    ('76941592', '障盟', 'https://zh.wikipedia.org/wiki/中華民國身心障礙聯盟'),
    # 社團法人中華民國老人福利推動聯盟
    ('01032260', '老盟', 'https://zh.wikipedia.org/wiki/中華民國老人福利推動聯盟'),
    # 財團法人雲門文化藝術基金會
    ('76942543', '雲門', 'https://zh.wikipedia.org/wiki/雲門舞集'),
    ('76942543', '雲門舞集', 'https://zh.wikipedia.org/wiki/雲門舞集'),
    # 社團法人台灣防止虐待動物協會
    ('26828032', 'Taiwan SPCA', 'https://zh.wikipedia.org/wiki/台灣防止虐待動物協會'),
    # 社團法人台灣展翅協會
    ('01032732', '展翅協會', 'https://www.ecpat.org.tw/'),
    # 財團法人賑災基金會
    ('14545566', '賑災基金會', 'https://mohw.gov.tw/cp-2704-83103-1.html'),
    # 財團法人麥當勞叔叔之家慈善基金會
    ('20087779', '麥當勞叔叔之家', 'https://www.mcdonalds.com/tw/zh-tw/ronald-mcdonald-house-charities.html'),
    # 財團法人中華民國唐氏症基金會
    ('81598577', '唐氏症基金會', 'https://n.yam.com/Article/20260322805023'),
    # 財團法人癌症希望基金會
    ('26309904', '癌症希望基金會', 'https://health.udn.com/health/story/5999/9111177'),
    # 財團法人自然保育與環境資訊基金會
    ('93093329', '自然環資', 'https://www.ctee.com.tw/news/20250415700856-431208'),
    ('93093329', '環境資訊中心', 'https://e-info.org.tw/about-en'),
    # 財團法人臺北市安麗希望工場慈善基金會
    ('31895762', '安麗希望工場', 'https://n.yam.com/Article/20251212109568'),
    # 財團法人台灣賽珍珠社會福利基金會
    ('81588108', '賽珍珠基金會', 'https://www.nownews.com/news/6682424'),
]
