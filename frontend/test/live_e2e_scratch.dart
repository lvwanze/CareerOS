// 真实后端联调用例（不进入默认测试集，文件名不匹配 *_test.dart）。
//
// 用法：在 frontend/ 下执行 `flutter test test/live_e2e_scratch.dart`。
// setUpAll 会自动找 backend/.venv 的 python 并以 uvicorn 起后端；若
// 127.0.0.1:8000 已有服务在跑则直接复用，tearDownAll 只停自己起的那个。
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_dotenv/flutter_dotenv.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:frontend/career_profile.dart';
import 'package:frontend/main.dart';
import 'package:frontend/models/evidence_level.dart';
import 'package:frontend/models/skill_log.dart';
import 'package:frontend/recommendation_page.dart';
import 'package:frontend/services/api_service.dart';
import 'package:frontend/services/profile_storage.dart';
import 'package:frontend/skill_tree_page.dart';

const String _baseUrl = 'http://127.0.0.1:8000';

Process? _backendProcess;

void _useTallScreen(WidgetTester tester) {
  tester.view.devicePixelRatio = 1.0;
  tester.view.physicalSize = const Size(1280, 2600);
  addTearDown(tester.view.reset);
}

void main() {
  setUpAll(() async {
    // flutter_test 默认给 HttpClient 装了返回 400 的 mock，探活前先摘掉。
    HttpOverrides.global = null;
    if (await _backendHealthy()) {
      print('BACKEND >>> 复用 127.0.0.1:8000 上已在运行的后端');
      return;
    }
    final backend = _backendDir();
    final python = _pythonExecutable(backend);
    print('BACKEND >>> 自起后端：$python -m uvicorn packages.service.main:app（cwd=${backend.path}）');
    _backendProcess = await Process.start(
      python,
      <String>[
        '-m',
        'uvicorn',
        'packages.service.main:app',
        '--port',
        '8000',
        '--log-level',
        'warning',
      ],
      workingDirectory: backend.path,
    );
    _backendProcess!.stdout
        .transform(systemEncoding.decoder)
        .listen((line) => print('UVICORN >>> $line'));
    _backendProcess!.stderr
        .transform(systemEncoding.decoder)
        .listen((line) => print('UVICORN! >>> $line'));
    final deadline = DateTime.now().add(const Duration(seconds: 30));
    while (DateTime.now().isBefore(deadline)) {
      if (await _backendHealthy()) {
        print('BACKEND >>> 就绪');
        return;
      }
      await Future<void>.delayed(const Duration(milliseconds: 500));
    }
    throw StateError('后端 30 秒内未就绪：请先在 backend/.venv 装好依赖，或手动起 uvicorn');
  });

  tearDownAll(() async {
    final process = _backendProcess;
    _backendProcess = null;
    if (process != null) {
      process.kill();
      await process.exitCode.timeout(const Duration(seconds: 5), onTimeout: () => -1);
      print('BACKEND >>> 已停止自起的后端');
    }
  });

  setUp(() {
    HttpOverrides.global = null;
    dotenv.testLoad(fileInput: 'BASE_URL=$_baseUrl');
    SharedPreferences.setMockInitialValues(<String, Object>{});
  });

  testWidgets('问卷页：真实职业与技能知识库渲染', (tester) async {
    _useTallScreen(tester);
    await tester.runAsync(() async {
      await tester.pumpWidget(const MyApp());
      await _settle(tester, find.text('先认识一下你'));

      expect(find.text('先认识一下你'), findsOneWidget);
      final helper = tester.widgetList<Text>(find.byType(Text))
          .map((t) => t.data ?? '')
          .where((s) => s.contains('个职业来自后端知识库'));
      print('KB >>> ${helper.join()}');
      expect(helper.join(), contains('个职业来自后端知识库'));
    });
  });

  testWidgets('推荐页与发展树：真实响应字段可视化', (tester) async {
    _useTallScreen(tester);
    await tester.runAsync(() async {
      final skills = await ApiService.fetchSkills();
      expect(skills.length, greaterThanOrEqualTo(3));
      final profile = CareerProfile(
        name: '吕宛泽',
        targetRole: '数据分析',
        experience: '有项目经验',
        weeklyHours: 8,
        occupationId: null,
        skills: <ProfileSkill>[
          ProfileSkill(
              skillId: skills[0].skillId,
              name: skills[0].displayName,
              selfLevel: 4,
              evidenceLevel: 'project'),
          ProfileSkill(
              skillId: skills[1].skillId,
              name: skills[1].displayName,
              selfLevel: 3,
              evidenceLevel: 'none'),
          ProfileSkill(
              skillId: skills[2].skillId,
              name: skills[2].displayName,
              selfLevel: 1,
              evidenceLevel: 'self'),
        ],
      );

      final result = await ApiService.fetchRecommendations(profile.toJson());
      expect(result.recommendations, isNotEmpty);
      final first = result.recommendations.first;
      print('REC >>> ${first.occupationNameZh} score=${first.matchScore} '
          'reasons=${first.recommendationReasons.length} gaps=${first.skillGaps.length} '
          'paths=${result.developmentPaths.length}');
      expect(first.recommendationReasons, isNotEmpty);
      expect(first.skillsToImprove, isNotEmpty);
      final statuses = first.skillGaps.map((g) => g.status).toSet();
      print('STATUS >>> $statuses');

      final treeProfile = CareerProfile(
        name: profile.name,
        targetRole: first.occupationNameZh,
        experience: profile.experience,
        skills: profile.skills,
        weeklyHours: profile.weeklyHours,
        occupationId: first.occupationId,
      );
      final seedStorage = await ProfileStorage.open();
      await seedStorage.saveProfile(treeProfile);

      await tester.pumpWidget(MaterialApp(
        home: RecommendationPage(profile: treeProfile),
        onGenerateRoute: (settings) => MaterialPageRoute<void>(
          builder: (_) => settings.name == '/skill-tree'
              ? SkillTreePage(profile: treeProfile)
              : RecommendationPage(profile: treeProfile),
        ),
      ));
      await _settle(tester, find.text('匹配依据'));
      expect(find.text('匹配依据'), findsWidgets);
      expect(find.textContaining('% 匹配'), findsWidgets);
      expect(find.text('优先补的能力差距'), findsWidgets);
      expect(find.textContaining('已掌握 '), findsWidgets);

      await tester.tap(find.text('查看发展路径').first);
      await tester.pump();
      await _settle(tester, find.textContaining(' 发展树'));
      final tree = await ApiService.fetchCareerTree(first.occupationId);
      print('TREE >>> ${tree.occupationNameZh} nodeCount=${tree.nodeCount} '
          'maxDepth=${tree.maxDepth} categories=${tree.categories.length} '
          'skills=${tree.skillNodes.length} priorities='
          '${tree.skillNodes.map((n) => n.priority).join(",")}');
      expect(find.text('${tree.occupationNameZh} 发展树'), findsOneWidget);
      expect(find.textContaining('${tree.nodeCount} 节点'), findsOneWidget);
      expect(find.textContaining('项技能'), findsWidgets);
      // 每个技能节点带自评与目标（发展树核心交互）
      expect(find.textContaining('我的自评：'), findsWidgets);
      expect(find.textContaining('职业要求：'), findsWidgets);
      expect(find.text('更新自评'), findsWidgets);
      // mock 树的 SK001/SK002 不能出现在任何节点文本里
      expect(find.textContaining('SK00'), findsNothing);
      // 类别分组标题来自 TreeNode.skill_name
      for (final category in tree.categories) {
        expect(
            find.textContaining('${category.skillName}（'), findsWidgets,
            reason: '类别节点 ${category.nodeId} 未渲染');
      }

      // 更新第一项技能自评 → 写回本机画像并留下提升记录
      final firstSkillNode = tree.skillsOf(tree.categories.first.nodeId).first;
      final seeded = seedStorage.loadProfile()!;
      var currentLevel = 0;
      for (final skill in seeded.skills) {
        if (skill.skillId == firstSkillNode.skillId) {
          currentLevel = skill.selfLevel;
        }
      }
      final targetLevel = currentLevel == 4 ? 2 : 4;
      await tester.tap(find.text('更新自评').first);
      await tester.pumpAndSettle();
      await tester.tap(
          find.text('$targetLevel 级 · ${SkillLevel.labelOf(targetLevel)}'));
      await tester.pumpAndSettle();
      await _settle(tester, find.textContaining('上次提升：'), maxPumps: 60);
      final savedProfile = seedStorage.loadProfile()!;
      expect(
          savedProfile.skills
              .firstWhere((skill) => skill.skillId == firstSkillNode.skillId)
              .selfLevel,
          targetLevel);
      final history = seedStorage.loadSkillHistory()[firstSkillNode.skillId!]!;
      expect(history.last['from'], currentLevel);
      expect(history.last['to'], targetLevel);
      expect(find.textContaining('上次提升：'), findsOneWidget);

      // 生成学习目标与规划：未配置密钥或余额不足时后端降级为规则建议，
      // AI / 规则两种都算成功，但来源标注必须如实出现。
      await tester.tap(find.text('生成学习目标与规划').first);
      await tester.pump();
      await _settle(tester, find.text('重新生成'), maxPumps: 220);
      final sourceLabels = tester
          .widgetList<Text>(find.byType(Text))
          .map((text) => text.data ?? '')
          .where((text) => text == 'AI 生成' || text.startsWith('规则建议'))
          .toList();
      print('ADVICE >>> source=$sourceLabels');
      expect(sourceLabels, isNotEmpty);

      // 学习进步记录：添加一条本周记录 → 周统计出现在面板与卡片上
      await tester.tap(find.text('学习记录').first);
      await tester.pumpAndSettle();
      expect(find.text('添加记录'), findsOneWidget);
      await tester.tap(find.text('添加记录'));
      await tester.pumpAndSettle();
      expect(find.textContaining('1 次 · 30 分钟'), findsWidgets);

      // 周总结：真实大模型或规则降级，来源如实出现
      await tester.tap(find.text('生成本周总结与下一步建议'));
      await tester.pump();
      await _settle(tester, find.text('重新生成本周总结'), maxPumps: 220);
      expect(find.textContaining('本周总结'), findsWidgets);

      // 关闭面板后，卡片上出现本周记录摘要
      await tester.tapAt(const Offset(20, 20));
      await tester.pumpAndSettle();
      expect(find.textContaining('本周记录：1 次'), findsOneWidget);
      expect(
          seedStorage.loadSkillLogs()[firstSkillNode.skillId!]!.last.minutes, 30);
    });
  });

  testWidgets('目标职业置顶：career_goals.target_occupations 端到端生效', (tester) async {
    await tester.runAsync(() async {
      final skills = await ApiService.fetchSkills();
      final occupations = await ApiService.fetchOccupations();
      final baseProfile = CareerProfile(
        name: '吕宛泽',
        targetRole: '数据分析',
        experience: '有项目经验',
        weeklyHours: 8,
        occupationId: null,
        skills: <ProfileSkill>[
          ProfileSkill(
              skillId: skills[0].skillId,
              name: skills[0].displayName,
              selfLevel: 2,
              evidenceLevel: 'self'),
          ProfileSkill(
              skillId: skills[1].skillId,
              name: skills[1].displayName,
              selfLevel: 1,
              evidenceLevel: 'none'),
        ],
      );
      final baseline = await ApiService.fetchRecommendations(baseProfile.toJson());
      final topIds =
          baseline.recommendations.map((rec) => rec.occupationId).toSet();
      final candidate =
          occupations.firstWhere((item) => !topIds.contains(item.occupationId));

      final targetProfile = baseProfile.copyWith(occupationId: candidate.occupationId);
      final result =
          await ApiService.fetchRecommendations(targetProfile.toJson());
      final first = result.recommendations.first;
      print('TARGET >>> 默认 Top-5 之外选中 ${candidate.nameZh}，'
          '返回第一条=${first.occupationNameZh} '
          'reason=${first.recommendationReasons.first}');
      expect(first.occupationId, candidate.occupationId);
      expect(first.recommendationReasons.first, contains('目标方向'));
      expect(result.recommendations.length, lessThanOrEqualTo(5));
    });
  });

  testWidgets('发展树：职业 ID 不存在时显示 404 原因而不是空树', (tester) async {    _useTallScreen(tester);
    await tester.runAsync(() async {
      const missingId = 'OCC-ONET-99-9999.99';
      final storage = await ProfileStorage.open();
      await storage.saveProfile(CareerProfile(
        name: '吕宛泽',
        targetRole: '数据分析',
        experience: '有项目经验',
        weeklyHours: 8,
        occupationId: missingId,
        skills: const [
          ProfileSkill(
              skillId: 'SKILL-ONET-2.A.1.a',
              name: '阅读理解',
              selfLevel: 3,
              evidenceLevel: 'course'),
        ],
      ));

      await tester.pumpWidget(MaterialApp(
        home: SkillTreePage(
          profile: CareerProfile(
            name: '吕宛泽',
            targetRole: '数据分析',
            experience: '有项目经验',
            weeklyHours: 8,
            occupationId: missingId,
            skills: const [
              ProfileSkill(
                  skillId: 'SKILL-ONET-2.A.1.a',
                  name: '阅读理解',
                  selfLevel: 3,
                  evidenceLevel: 'course'),
            ],
          ),
        ),
      ));
      await _settle(tester, find.text('发展树读取失败'));
      expect(find.text('发展树读取失败'), findsOneWidget);
      expect(find.textContaining('职业不存在：$missingId'), findsOneWidget);
      expect(find.text('还没有选定职业方向'), findsNothing);
      expect(find.text('更新自评'), findsNothing);
      expect(find.text('重试'), findsOneWidget);
    });
  });

  test('进度持久化：画像/收藏/自评提升记录写读一致', () async {
    HttpOverrides.global = null;
    SharedPreferences.setMockInitialValues(<String, Object>{});
    final storage = await ProfileStorage.open();
    expect(storage.loadProfile(), isNull);
    expect(storage.loadSkillHistory(), isEmpty);

    final profile = CareerProfile(
      name: '吕宛泽',
      targetRole: '算法工程师',
      experience: '有项目经验',
      weeklyHours: 9,
      occupationId: 'occ_a',
      skills: const [
        ProfileSkill(
            skillId: 'sk_1', name: 'Python', selfLevel: 1, evidenceLevel: 'project'),
      ],
    );
    await storage.saveProfile(profile);
    final restored = storage.loadProfile()!;
    expect(restored.name, '吕宛泽');
    expect(restored.weeklyHours, 9);
    expect(restored.occupationId, 'occ_a');
    expect(restored.skills.single.selfLevel, 1);
    expect(restored.skills.single.evidenceLevel, 'project');

    await storage.saveOccupation('occ_b', saved: true);
    expect(storage.loadSavedOccupations(), contains('occ_b'));

    // 更新自评 → 写回画像 + 追加提升记录（发展树「记录提升」的持久化底座）
    final updated =
        await storage.updateSkillSelfLevel('sk_1', name: 'Python', selfLevel: 3);
    expect(updated!.skills.single.selfLevel, 3);
    expect(storage.loadProfile()!.skills.single.selfLevel, 3);
    final history = storage.loadSkillHistory()['sk_1']!;
    expect(history.single['from'], 1);
    expect(history.single['to'], 3);

    // 画像里没有的技能按默认证据 self 补一条
    final added =
        await storage.updateSkillSelfLevel('sk_new', name: 'SQL', selfLevel: 2);
    expect(added!.skills.map((skill) => skill.skillId), contains('sk_new'));
    expect(
        added.skills
            .firstWhere((skill) => skill.skillId == 'sk_new')
            .evidenceLevel,
        'self');
    expect(EvidenceLevel.defaultLevel, 'self');

    // 学习进步记录：追加并按周读取
    await storage.addSkillLog(
        'sk_1',
        const SkillLogEntry(
            date: '2026-12-01', minutes: 45, activity: '课程学习', note: '第一章'));
    final logs = storage.loadSkillLogs()['sk_1']!;
    expect(logs.single.minutes, 45);
    expect(logs.single.activity, '课程学习');
    expect(logs.single.note, '第一章');
    expect(isInWeek(logs.single, '2026-12-01'), isTrue);
    expect(isInWeek(logs.single, '2026-12-08'), isFalse);
  });

  testWidgets('异常态：BASE_URL 缺失与后端不可达', (tester) async {
    _useTallScreen(tester);
    HttpOverrides.global = null;
    dotenv.testLoad(fileInput: 'OTHER=1');
    SharedPreferences.setMockInitialValues(<String, Object>{});
    await tester.runAsync(() async {
      await tester.pumpWidget(const MyApp());
      await _settle(tester, find.textContaining('无法读取职业与技能知识库'));
      expect(find.text('无法读取职业与技能知识库：请在 .env 中配置 BASE_URL'), findsOneWidget);
      expect(find.text('重试'), findsOneWidget);
    });

    dotenv.testLoad(fileInput: 'BASE_URL=http://127.0.0.1:9');
    await tester.pumpWidget(const SizedBox.shrink());
    await tester.runAsync(() async {
      await tester.pumpWidget(const MyApp());
      await _settle(tester, find.textContaining('连不上服务'));
      final unreachable = tester
          .widgetList<Text>(find.byType(Text))
          .map((t) => t.data ?? '')
          .firstWhere((s) => s.startsWith('无法读取职业与技能知识库'));
      expect(unreachable, startsWith('无法读取职业与技能知识库：连不上服务：'));
      expect(find.text('重试'), findsOneWidget);
    });
  });

  testWidgets('异常态：后端接受连接但不响应，8 秒超时落到错误态', (tester) async {
    _useTallScreen(tester);
    HttpOverrides.global = null;
    await tester.runAsync(() async {
      // 只 bind 不 accept：TCP 握手由内核 backlog 完成，HTTP 请求永远等不到响应。
      final silent = await ServerSocket.bind(InternetAddress.loopbackIPv4, 0);
      addTearDown(() => silent.close());
      dotenv.testLoad(fileInput: 'BASE_URL=http://127.0.0.1:${silent.port}');
      SharedPreferences.setMockInitialValues(<String, Object>{});

      final stopwatch = Stopwatch()..start();
      await tester.pumpWidget(const MyApp());
      await _settle(tester, find.textContaining('秒无响应'), maxPumps: 80);
      stopwatch.stop();

      final message = tester
          .widgetList<Text>(find.byType(Text))
          .map((t) => t.data ?? '')
          .firstWhere((s) => s.startsWith('无法读取职业与技能知识库'),
              orElse: () => '');
      print('TIMEOUT >>> $message（${stopwatch.elapsed.inSeconds}s）');
      expect(message, contains('连不上服务'));
      expect(message, contains('秒无响应'));
      expect(stopwatch.elapsed, lessThan(const Duration(seconds: 15)));
      expect(find.text('重试'), findsOneWidget);
    });
  });

  testWidgets('重进填报页：已存画像自动回填', (tester) async {
    _useTallScreen(tester);
    await tester.runAsync(() async {
      final skills = await ApiService.fetchSkills();
      final occupations = await ApiService.fetchOccupations();
      final storage = await ProfileStorage.open();
      await storage.saveProfile(CareerProfile(
        name: '吕宛泽',
        targetRole: '数据分析',
        experience: '有项目经验',
        weeklyHours: 11,
        occupationId: occupations.first.occupationId,
        skills: <ProfileSkill>[
          ProfileSkill(
            skillId: skills.first.skillId,
            name: skills.first.displayName,
            selfLevel: 3,
            evidenceLevel: 'course',
          ),
        ],
      ));

      await tester.pumpWidget(const MyApp());
      await _settle(tester, find.text('先认识一下你'));
      expect(find.text('先认识一下你'), findsOneWidget);
      final filled = tester
          .widgetList<TextFormField>(find.byType(TextFormField))
          .map((f) => f.controller?.text ?? f.initialValue ?? '')
          .toList();
      print('RESTORE >>> $filled');
      expect(filled, contains('吕宛泽'));
      expect(find.text('已选 1 项'), findsOneWidget);
      expect(find.textContaining('有项目经验'), findsWidgets);
      // 技能列表改为按类别分组并带说明后页面变长，低于视口的条目需要滚动才会构建。
      await tester.scrollUntilVisible(
        find.textContaining('11 小时 / 周'),
        500,
        scrollable: find.byType(Scrollable).first,
      );
      expect(find.textContaining('11 小时 / 周'), findsOneWidget);
      expect(find.textContaining('证据：课程或培训'), findsOneWidget);
      expect(find.textContaining('做过完整项目'), findsOneWidget);
    });
  });
}

Future<void> _settle(WidgetTester tester, Finder finder,
    {int maxPumps = 40}) async {
  for (var i = 0; i < maxPumps; i++) {
    if (finder.evaluate().isNotEmpty) return;
    await Future<void>.delayed(const Duration(milliseconds: 150));
    await tester.pump(const Duration(milliseconds: 150));
  }
  final texts = tester
      .widgetList<Text>(find.byType(Text))
      .map((t) => t.data ?? '')
      .where((s) => s.isNotEmpty)
      .take(12)
      .join(' | ');
  final errors = tester.takeException();
  print('SETTLE-FAIL >>> $texts');
  print('EXCEPTION >>> $errors');
}

Future<bool> _backendHealthy() async {
  final client = HttpClient()
    ..connectionTimeout = const Duration(seconds: 1);
  try {
    final request = await client.getUrl(Uri.parse('$_baseUrl/health'));
    final response = await request.close().timeout(const Duration(seconds: 2));
    await response.drain<void>();
    return response.statusCode == 200;
  } catch (_) {
    return false;
  } finally {
    client.close(force: true);
  }
}

Directory _backendDir() {
  final candidates = <Directory>[Directory('backend'), Directory('../backend')];
  for (final dir in candidates) {
    if (File('${dir.path}/packages/service/main.py').existsSync()) return dir;
  }
  throw StateError('找不到 backend/ 目录（当前 cwd: ${Directory.current.path}）');
}

String _pythonExecutable(Directory backend) {
  final candidates = <String>[
    '${backend.path}/.venv/Scripts/python.exe', // Windows
    '${backend.path}/.venv/bin/python', // macOS / Linux
  ];
  for (final path in candidates) {
    if (File(path).existsSync()) return path;
  }
  return 'python';
}
