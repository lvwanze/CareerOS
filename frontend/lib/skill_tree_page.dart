import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'career_navigation.dart';
import 'career_profile.dart';
import 'models/career_tree.dart';
import 'models/evidence_level.dart';
import 'models/learning_advice.dart';
import 'models/progress_review.dart';
import 'models/skill_log.dart';
import 'services/api_service.dart';
import 'services/profile_storage.dart';

/// 发展树页：数据来自 `GET /api/v1/tree/{occupation_id}`（api_spec §3.6）。
///
/// 2026-12-01 起发展树是「目标到规划」的唯一入口：每个技能节点叠加
/// 我的自评（可更新并写回本机画像）、与职业要求的差额、逐项学习目标与规划
/// （大模型生成，失败降级规则建议并如实标注来源）。更新自评即「记录提升」，
/// 下一次推荐会按新等级重新计算差距；「学习记录」按周留痕并可生成周总结
/// 与下一步建议（api_spec §3.10），记录本身长期保存在本机。
class SkillTreePage extends StatefulWidget {
	const SkillTreePage({required this.profile, super.key});

	final CareerProfile profile;

	@override
	State<SkillTreePage> createState() => _SkillTreePageState();
}

class _SkillTreePageState extends State<SkillTreePage> {
	late CareerProfile _profile = widget.profile;
	final Map<String, int> _selfLevels = <String, int>{};
	final Map<String, String> _evidences = <String, String>{};
	final Map<String, LearningAdvice> _advice = <String, LearningAdvice>{};
	final Set<String> _loading = <String>{};
	final Map<String, String> _errors = <String, String>{};
	final Map<String, Map<String, dynamic>> _lastChanges =
			<String, Map<String, dynamic>>{};
	final Map<String, List<SkillLogEntry>> _logs = <String, List<SkillLogEntry>>{};
	ProfileStorage? _storage;
	CareerTree? _tree;
	late Future<void> _restore;

	@override
	void initState() {
		super.initState();
		_restore = _load();
	}

	Future<void> _load() async {
		final storage = await ProfileStorage.open();
		// 技能自评以本机画像为准（问卷可能刚重填过），职业选择以上一页传入的为准。
		final stored = storage.loadProfile();
		if (stored != null) {
			_profile = CareerProfile(
				name: stored.name,
				targetRole: widget.profile.targetRole,
				experience: stored.experience,
				skills: stored.skills,
				weeklyHours: stored.weeklyHours,
				occupationId: widget.profile.occupationId ?? stored.occupationId,
			);
		}
		_selfLevels.clear();
		_evidences.clear();
		for (final skill in _profile.skills) {
			_selfLevels[skill.skillId] = skill.selfLevel;
			_evidences[skill.skillId] = skill.evidenceLevel;
		}
		final history = storage.loadSkillHistory();
		_lastChanges.clear();
		for (final entry in history.entries) {
			if (entry.value.isNotEmpty) {
				_lastChanges[entry.key] = entry.value.last;
			}
		}
		CareerTree? tree;
		final occupationId = _profile.occupationId;
		if (occupationId != null) {
			tree = await ApiService.fetchCareerTree(occupationId);
		}
		final logs = storage.loadSkillLogs();
		if (!mounted) return;
		setState(() {
			_storage = storage;
			_tree = tree;
			_logs
				..clear()
				..addAll(logs);
		});
	}

	int _selfLevelOf(CareerTreeNode node) =>
			node.skillId == null ? 0 : (_selfLevels[node.skillId!] ?? 0);

	Future<void> _editSelfLevel(CareerTreeNode node) async {
		final skillId = node.skillId;
		if (skillId == null) return;
		final current = _selfLevels[skillId] ?? 0;
		final selected = await showDialog<int>(
			context: context,
			builder: (context) => SimpleDialog(
				title: Text('更新「${node.skillName}」的自评'),
				children: [
					for (var level = SkillLevel.min; level <= SkillLevel.max; level++)
						SimpleDialogOption(
							onPressed: () => Navigator.pop(context, level),
							child: Row(children: [
								Icon(
									level == current
											? Icons.radio_button_checked
											: Icons.radio_button_unchecked,
									size: 20,
								),
								const SizedBox(width: 10),
								Text('$level 级 · ${SkillLevel.labelOf(level)}'),
							]),
						),
				],
			),
		);
		if (selected == null || selected == current) return;
		final updated = await _storage?.updateSkillSelfLevel(
			skillId,
			name: node.skillName,
			selfLevel: selected,
		);
		if (!mounted) return;
		setState(() {
			_selfLevels[skillId] = selected;
			// 规划是按旧等级生成的，更新自评后作废，由用户决定是否重新生成
			_advice.remove(skillId);
			_errors.remove(skillId);
			if (updated != null) {
				_profile = updated.copyWith(occupationId: _profile.occupationId);
			}
			final records = _storage?.loadSkillHistory()[skillId];
			if (records != null && records.isNotEmpty) {
				_lastChanges[skillId] = records.last;
			}
		});
	}

	Future<void> _loadAdvice(CareerTreeNode node) async {
		final skillId = node.skillId;
		final occupationId = _profile.occupationId;
		if (skillId == null || occupationId == null || _loading.contains(skillId)) {
			return;
		}
		setState(() {
			_loading.add(skillId);
			_errors.remove(skillId);
		});
		try {
			final advice = await ApiService.fetchLearningAdvice(
				occupationId: occupationId,
				skillId: skillId,
				currentLevel: _selfLevels[skillId] ?? 0,
				requiredLevel: node.requiredLevel ?? 0,
				evidenceLevel: _evidences[skillId],
			);
			if (!mounted) return;
			setState(() => _advice[skillId] = advice);
		} on Exception catch (error) {
			if (!mounted) return;
			setState(() => _errors[skillId] = '$error');
		} finally {
			if (mounted) setState(() => _loading.remove(skillId));
		}
	}

	/// 打开某技能的「学习进步记录」底部面板：按周归档的学习笔记 + 添加记录 + 周总结。
	Future<void> _openLogs(CareerTreeNode node) async {
		final skillId = node.skillId;
		final occupationId = _profile.occupationId;
		if (skillId == null || occupationId == null) return;
		final weekStart = weekStartOf(DateTime.now());
		final all = (_logs[skillId] ?? const <SkillLogEntry>[]).toList();
		final savedReviews = _storage?.loadWeekReviews()[skillId] ??
				const <String, Map<String, dynamic>>{};
		await showModalBottomSheet<void>(
			context: context,
			isScrollControlled: true,
			showDragHandle: true,
			builder: (context) => _SkillLogSheet(
				node: node,
				occupationId: occupationId,
				currentLevel: _selfLevels[skillId] ?? 0,
				requiredLevel: node.requiredLevel ?? 0,
				weekStart: weekStart,
				initialEntries: all,
				savedReviews: savedReviews,
				onAdd: (entry) async {
					await _storage?.addSkillLog(skillId, entry);
					if (!mounted) return;
					setState(() {
						final records = _logs[skillId] ?? <SkillLogEntry>[];
						records.add(entry);
						_logs[skillId] = records;
					});
				},
				onRemove: (index) async {
					await _storage?.removeSkillLogAt(skillId, index);
					if (!mounted) return;
					setState(() {
						final records = _logs[skillId];
						if (records != null && index >= 0 && index < records.length) {
							records.removeAt(index);
						}
					});
				},
				onSaveReview: (weekStart, review) async {
					await _storage?.saveWeekReview(skillId, weekStart, review);
				},
			),
		);
	}

	@override
	Widget build(BuildContext context) {
		return Scaffold(
			appBar: AppBar(title: const Text('发展树')),
			body: FutureBuilder<void>(
				future: _restore,
				builder: (context, snapshot) {
					if (snapshot.connectionState != ConnectionState.done) {
						return const Center(child: CircularProgressIndicator());
					}
					if (snapshot.hasError) {
						return _LoadFailure(
							message: '${snapshot.error}',
							onRetry: () => setState(() => _restore = _load()),
						);
					}
					final tree = _tree;
					if (tree == null) {
						return _EmptyState(profile: widget.profile);
					}
					return _buildTree(tree);
				},
			),
			bottomNavigationBar: CareerNavigationBar(
					currentIndex: 2, profile: _profile),
		);
	}

	Widget _buildTree(CareerTree tree) {
		final skills = tree.skillNodes;
		final weekStart = weekStartOf(DateTime.now());
		final achieved = skills.where((node) {
			final required = node.requiredLevel ?? 0;
			return _selfLevelOf(node) >= required;
		}).length;
		final progress = skills.isEmpty ? 0.0 : achieved / skills.length;
		final muted = Theme.of(context).colorScheme.onSurfaceVariant;
		final root = tree.root;

		return Center(
			child: ConstrainedBox(
				constraints: const BoxConstraints(maxWidth: 820),
				child: ListView(
					padding: const EdgeInsets.fromLTRB(20, 12, 20, 30),
					children: [
						Text('${tree.occupationNameZh} 发展树',
								style: const TextStyle(
										fontSize: 27, fontWeight: FontWeight.w700)),
						const SizedBox(height: 8),
						Text(
							'职业要求 ${skills.length} 项技能，分属 ${tree.categories.length} 个类别；'
							'同级按 O*NET 重要度排列，编号是全树学习顺序。每个节点可更新自评，'
							'并生成对应这一项的「学习目标与规划」。',
							style: TextStyle(color: muted, height: 1.5),
						),
						const SizedBox(height: 4),
						Text('节点 ${root.skillName}（${root.nameEn ?? root.skillName}）'
								'来自知识库 ${tree.nodeCount} 节点 · ${tree.maxDepth + 1} 层',
								style: TextStyle(fontSize: 12, color: muted)),
						const SizedBox(height: 16),
						Card(child: Padding(
							padding: const EdgeInsets.all(18),
							child: Column(crossAxisAlignment: CrossAxisAlignment.start,
									children: [
								Row(children: [
									const Expanded(
											child: Text('我的达标进度',
													style: TextStyle(
															fontWeight: FontWeight.w700))),
									Text('$achieved / ${skills.length} 项'),
								]),
								const SizedBox(height: 12),
								LinearProgressIndicator(value: progress, minHeight: 8),
								const SizedBox(height: 10),
								Text('自评 ≥ 职业要求即视为达标（${(progress * 100).round()}%）'),
								const SizedBox(height: 4),
								Text(
									'更新自评会写回本机画像并记录这一次提升，下一次推荐按新等级重新计算差距。',
									style: TextStyle(fontSize: 12, color: muted),
								),
							]),
						)),
						const SizedBox(height: 8),
						for (final category in tree.categories) ...[
							_CategoryHeader(
								category: category,
								total: tree.skillsOf(category.nodeId).length,
							),
							...tree.skillsOf(category.nodeId).map(
								(node) => _SkillTile(
									node: node,
									selfLevel: _selfLevelOf(node),
									evidenceLevel: _evidences[node.skillId ?? ''],
									advice: _advice[node.skillId],
									loading: _loading.contains(node.skillId),
									error: _errors[node.skillId],
									lastChange: _lastChanges[node.skillId ?? ''],
									weeklyLogs: (_logs[node.skillId] ?? const <SkillLogEntry>[])
										.where((entry) => isInWeek(entry, weekStart))
										.toList(),
									onEditSelfLevel: () => _editSelfLevel(node),
									onOpenLogs: () => _openLogs(node),
									onLoadAdvice: () => _loadAdvice(node),
								),
							),
						],
						const SizedBox(height: 10),
						FilledButton.icon(
							onPressed: () => Navigator.pushNamed(
								context,
								'/recommendation',
								arguments: _profile,
							),
							icon: const Icon(Icons.explore_outlined),
							label: const Text('回到方向推荐'),
							style: FilledButton.styleFrom(
									minimumSize: const Size.fromHeight(50)),
						),
					],
				),
			),
		);
	}
}

class _CategoryHeader extends StatelessWidget {
	const _CategoryHeader({required this.category, required this.total});

	final CareerTreeNode category;
	final int total;

	@override
	Widget build(BuildContext context) {
		final muted = Theme.of(context).colorScheme.onSurfaceVariant;
		return Padding(
			padding: const EdgeInsets.fromLTRB(2, 18, 2, 8),
			child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
				Row(children: [
					Icon(Icons.folder_open_outlined, size: 18, color: muted),
					const SizedBox(width: 6),
					Text('${category.skillName}（$total 项）',
							style: const TextStyle(
									fontSize: 17, fontWeight: FontWeight.w700)),
					const SizedBox(width: 8),
					Text(category.nameEn ?? '', style: TextStyle(fontSize: 12, color: muted)),
				]),
				const SizedBox(height: 4),
				Text(category.description, style: TextStyle(fontSize: 12, color: muted, height: 1.4)),
			]),
		);
	}
}

class _SkillTile extends StatelessWidget {
	const _SkillTile({
		required this.node,
		required this.selfLevel,
		required this.evidenceLevel,
		required this.advice,
		required this.loading,
		required this.error,
		required this.lastChange,
		required this.weeklyLogs,
		required this.onEditSelfLevel,
		required this.onOpenLogs,
		required this.onLoadAdvice,
	});

	final CareerTreeNode node;
	final int selfLevel;
	final String? evidenceLevel;
	final LearningAdvice? advice;
	final bool loading;
	final String? error;
	final Map<String, dynamic>? lastChange;
	final List<SkillLogEntry> weeklyLogs;
	final VoidCallback onEditSelfLevel;
	final VoidCallback onOpenLogs;
	final VoidCallback onLoadAdvice;

	@override
	Widget build(BuildContext context) {
		final muted = Theme.of(context).colorScheme.onSurfaceVariant;
		final primary = Theme.of(context).colorScheme.primary;
		final required = node.requiredLevel ?? 0;
		final gap = (required - selfLevel).clamp(0, 4);
		final done = gap == 0;
		final color = done ? primary : const Color(0xFF9BA7A0);

		return IntrinsicHeight(child: Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
			SizedBox(width: 42, child: Column(children: [
				Container(
					width: 34,
					height: 34,
					alignment: Alignment.center,
					decoration: BoxDecoration(
						shape: BoxShape.circle,
						color: done ? color : Colors.white,
						border: Border.all(color: color, width: 1.5),
					),
					child: Text('${node.priority}', style: TextStyle(color: color)),
				),
				Expanded(
					child: Container(
						width: 2,
						margin: const EdgeInsets.symmetric(vertical: 4),
						color: const Color(0xFFD9DFDA),
					),
				),
			])),
			const SizedBox(width: 8),
			Expanded(child: Card(
				margin: const EdgeInsets.only(bottom: 12),
				child: Padding(
					padding: const EdgeInsets.fromLTRB(14, 10, 10, 12),
					child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
						Row(children: [
							Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start,
									children: [
								Text(node.skillName,
										style: const TextStyle(
												fontSize: 16, fontWeight: FontWeight.w700)),
								if (node.nameEn != null && node.nameEn!.isNotEmpty)
									Text(node.nameEn!,
											style: TextStyle(fontSize: 12, color: muted)),
							])),
							TextButton.icon(
								onPressed: onOpenLogs,
								icon: const Icon(Icons.history, size: 16),
								label: const Text('学习记录'),
							),
							TextButton.icon(
								onPressed: onEditSelfLevel,
								icon: const Icon(Icons.edit_outlined, size: 16),
								label: const Text('更新自评'),
							),
						]),
						if (node.description.isNotEmpty) ...[
							const SizedBox(height: 4),
							Text(node.description,
									style: TextStyle(color: muted, height: 1.35)),
						],
						const SizedBox(height: 10),
						Wrap(spacing: 8, runSpacing: 6, children: [
							Chip(
								label: Text('我的自评：${SkillLevel.labelOf(selfLevel)}'),
								visualDensity: VisualDensity.compact,
							),
							Chip(
								label: Text('职业要求：${SkillLevel.labelOf(required)}'),
								visualDensity: VisualDensity.compact,
							),
							Chip(
								label: Text(done ? '已达标' : '差 $gap 级'),
								visualDensity: VisualDensity.compact,
								backgroundColor:
										done ? primary.withValues(alpha: 0.12) : null,
								labelStyle: TextStyle(
									fontWeight: FontWeight.w600,
									color: done ? primary : null,
								),
							),
						]),
						const SizedBox(height: 6),
						Text(
							'证据：${EvidenceLevel.labelOf(evidenceLevel ?? 'none')}'
							'  ·  重要度 ${node.importance?.toStringAsFixed(2) ?? '-'}',
							style: TextStyle(fontSize: 12, color: muted),
						),
						if (lastChange != null) ...[
							const SizedBox(height: 2),
							Text(
								'上次提升：${lastChange!['date']} '
								'自评 ${lastChange!['from']} → ${lastChange!['to']} 级',
								style: TextStyle(fontSize: 12, color: primary),
							),
						],
						if (weeklyLogs.isNotEmpty) ...[
							const SizedBox(height: 2),
							Text(
								'本周记录：${weeklyLogs.length} 次 · '
								'${weeklyLogs.fold<int>(0, (sum, entry) => sum + entry.minutes)} 分钟',
								style: TextStyle(fontSize: 12, color: primary),
							),
						],
						const SizedBox(height: 10),
						if (loading)
							const Padding(
								padding: EdgeInsets.symmetric(vertical: 8),
								child: Row(children: [
									SizedBox(
										width: 16,
										height: 16,
										child: CircularProgressIndicator(strokeWidth: 2),
									),
									SizedBox(width: 10),
									Text('正在生成学习目标与规划…'),
								]),
							)
						else if (error != null) ...[
							Text('学习规划获取失败：$error',
									style: TextStyle(
											color: Theme.of(context).colorScheme.error,
											height: 1.4)),
							const SizedBox(height: 6),
							OutlinedButton.icon(
								onPressed: onLoadAdvice,
								icon: const Icon(Icons.refresh, size: 18),
								label: const Text('重试'),
							),
						] else if (advice != null) ...[
							Container(
								width: double.infinity,
								padding: const EdgeInsets.all(10),
								decoration: BoxDecoration(
									color: primary.withValues(alpha: 0.06),
									borderRadius: BorderRadius.circular(8),
								),
								child: Column(crossAxisAlignment: CrossAxisAlignment.start,
										children: [
									Row(children: [
										Icon(
											advice!.fromAi
													? Icons.auto_awesome_outlined
													: Icons.rule_outlined,
											size: 16,
											color: primary,
										),
										const SizedBox(width: 6),
										Text(advice!.sourceLabel,
												style: TextStyle(
														fontSize: 12,
														fontWeight: FontWeight.w600,
														color: primary)),
									]),
									const SizedBox(height: 6),
									SelectableText(advice!.advice,
											style: const TextStyle(height: 1.5)),
									if (!advice!.fromAi) ...[
										const SizedBox(height: 8),
										Text(
											'在 backend/.env 配置 LLM_API_KEY 后重新生成，即可切换为大模型版本。',
											style: TextStyle(fontSize: 12, color: muted),
										),
									],
								]),
							),
							const SizedBox(height: 4),
							Align(
								alignment: Alignment.centerRight,
								child: TextButton.icon(
									onPressed: onLoadAdvice,
									icon: const Icon(Icons.refresh, size: 16),
									label: const Text('重新生成'),
								),
							),
						] else
							OutlinedButton.icon(
								onPressed: onLoadAdvice,
								icon: const Icon(Icons.auto_awesome_outlined, size: 18),
								label: const Text('生成学习目标与规划'),
							),
					]),
				),
			)),
		]));
	}
}

/// 归档里的一条学习记录：单行摘要（日期 / 形式 / 时长 / 附件标记），
/// 点行弹详情查阅笔记全文、复制链接，删除也在详情里。
class _LogEntryRow extends StatelessWidget {
	const _LogEntryRow({
		required this.entry,
		required this.onOpen,
	});

	final SkillLogEntry entry;
	final VoidCallback onOpen;

	@override
	Widget build(BuildContext context) {
		final muted = Theme.of(context).colorScheme.onSurfaceVariant;
		final primary = Theme.of(context).colorScheme.primary;
		final date = DateTime.tryParse(entry.date);
		final hasNote = entry.note != null && entry.note!.isNotEmpty;
		return Material(
			color: Colors.transparent,
			child: InkWell(
				onTap: onOpen,
				borderRadius: BorderRadius.circular(8),
				child: Container(
					width: double.infinity,
					margin: const EdgeInsets.only(bottom: 6),
					padding: const EdgeInsets.fromLTRB(10, 7, 8, 7),
					decoration: BoxDecoration(
						color: const Color(0xFFF4F6F3),
						borderRadius: BorderRadius.circular(8),
					),
					child: Row(children: [
						Text(date == null ? entry.date : monthDay(date),
								style: const TextStyle(
										fontSize: 12, fontWeight: FontWeight.w600)),
						const SizedBox(width: 8),
						Text(entry.activity, style: TextStyle(fontSize: 12, color: muted)),
						const SizedBox(width: 8),
						Text('${entry.minutes} 分钟',
								style: TextStyle(fontSize: 12, color: primary)),
						const Spacer(),
						if (hasNote)
							Padding(
								padding: const EdgeInsets.only(right: 4),
								child: Icon(Icons.sticky_note_2_outlined,
										size: 14, color: muted),
							),
						if (entry.links.isNotEmpty)
							Padding(
								padding: const EdgeInsets.only(right: 4),
								child: Icon(Icons.link, size: 14, color: muted),
							),
						Icon(Icons.chevron_right, size: 16, color: muted),
					]),
				),
			),
		);
	}
}

class _LoadFailure extends StatelessWidget {
	const _LoadFailure({required this.message, required this.onRetry});

	final String message;
	final VoidCallback onRetry;

	@override
	Widget build(BuildContext context) {
		final muted = Theme.of(context).colorScheme.onSurfaceVariant;
		return Center(child: Padding(
			padding: const EdgeInsets.all(24),
			child: Column(mainAxisSize: MainAxisSize.min, children: [
				const Icon(Icons.cloud_off_outlined, size: 42),
				const SizedBox(height: 12),
				Text('发展树读取失败',
						style: const TextStyle(fontSize: 17, fontWeight: FontWeight.w700)),
				const SizedBox(height: 6),
				Text(message,
						style: TextStyle(color: muted, height: 1.4), textAlign: TextAlign.center),
				const SizedBox(height: 6),
				Text('发展树按职业 ID 现拼，接口不会用空树代替失败，所以这里能看到具体原因。',
						style: TextStyle(fontSize: 12, color: muted), textAlign: TextAlign.center),
				const SizedBox(height: 16),
				OutlinedButton(onPressed: onRetry, child: const Text('重试')),
			]),
		));
	}
}

class _EmptyState extends StatelessWidget {
	const _EmptyState({required this.profile});

	final CareerProfile profile;

	@override
	Widget build(BuildContext context) {
		final muted = Theme.of(context).colorScheme.onSurfaceVariant;
		return Center(
			child: Padding(
				padding: const EdgeInsets.all(24),
				child: Column(mainAxisSize: MainAxisSize.min, children: [
					const Icon(Icons.account_tree_outlined, size: 42),
					const SizedBox(height: 12),
					const Text('还没有选定职业方向'),
					const SizedBox(height: 6),
					Text('发展树需要一个职业 ID，先在推荐页从 Top-5 结果里选一个方向。',
							style: TextStyle(color: muted), textAlign: TextAlign.center),
					const SizedBox(height: 16),
					FilledButton.icon(
						onPressed: () => Navigator.pushReplacementNamed(
								context, '/recommendation', arguments: profile),
						icon: const Icon(Icons.explore_outlined),
						label: const Text('回到方向推荐'),
					),
				]),
			),
		);
	}
}

/// 单技能的「学习进步记录」面板：按周归档的学习笔记（可带链接、可删除）、
/// 添加记录、周总结。
///
/// 记录通过 [onAdd] 追加、[onRemove] 删除，长期保存在本机；周总结交给
/// `POST /api/v1/progress-review`，生成结果通过 [onSaveReview] 按周归档，
/// 大模型生成失败时后端降级规则建议，来源徽标如实区分 AI / 规则。
class _SkillLogSheet extends StatefulWidget {
	const _SkillLogSheet({
		required this.node,
		required this.occupationId,
		required this.currentLevel,
		required this.requiredLevel,
		required this.weekStart,
		required this.initialEntries,
		required this.savedReviews,
		required this.onAdd,
		required this.onRemove,
		required this.onSaveReview,
	});

	final CareerTreeNode node;
	final String occupationId;
	final int currentLevel;
	final int requiredLevel;
	final String weekStart;
	final List<SkillLogEntry> initialEntries;
	final Map<String, Map<String, dynamic>> savedReviews;
	final Future<void> Function(SkillLogEntry entry) onAdd;
	final Future<void> Function(int index) onRemove;
	final Future<void> Function(String weekStart, ProgressReview review)
			onSaveReview;

	@override
	State<_SkillLogSheet> createState() => _SkillLogSheetState();
}

class _SkillLogSheetState extends State<_SkillLogSheet> {
	late final List<SkillLogEntry> _entries = widget.initialEntries.toList();
	final TextEditingController _noteDraftController = TextEditingController();
	final TextEditingController _linksController = TextEditingController();
	String _draftNote = '';
	late final Map<String, ProgressReview> _reviews = <String, ProgressReview>{
		for (final entry in widget.savedReviews.entries)
			if (entry.value['review'] is String &&
					(entry.value['review'] as String).isNotEmpty)
				entry.key: ProgressReview.fromJson(entry.value),
	};
	int _minutes = 30;
	String _activity = skillLogActivities.first;
	bool _saving = false;
	bool _reviewLoading = false;
	String? _reviewError;

	@override
	void dispose() {
		_noteDraftController.dispose();
		_linksController.dispose();
		super.dispose();
	}

	List<SkillLogEntry> get _weekEntries => _entries
			.where((entry) => isInWeek(entry, widget.weekStart))
			.toList();

	ProgressReview? get _weekReview => _reviews[widget.weekStart];

	int get _totalMinutes =>
			_weekEntries.fold<int>(0, (sum, entry) => sum + entry.minutes);

	int get _activeDays => _weekEntries.map((entry) => entry.date).toSet().length;

	bool get _reviewStale {
		final review = _weekReview;
		if (review == null) return false;
		return review.count != _weekEntries.length ||
				review.totalMinutes != _totalMinutes;
	}

	Future<void> _addEntry() async {
		if (_saving) return;
		setState(() => _saving = true);
		final note = _draftNote;
		final links = _linksController.text
				.split(RegExp(r'[\s,，]+'))
				.where((link) => link.isNotEmpty)
				.take(5)
				.toList();
		final entry = SkillLogEntry(
			date: formatDate(DateTime.now()),
			minutes: _minutes,
			activity: _activity,
			note: note.isEmpty ? null : note,
			links: links,
		);
		await widget.onAdd(entry);
		if (!mounted) return;
		setState(() {
			_entries.add(entry);
			_saving = false;
			_reviewError = null;
			_draftNote = '';
		});
		_noteDraftController.clear();
		_linksController.clear();
	}

	Future<void> _removeEntry(SkillLogEntry entry) async {
		final index = _entries.indexOf(entry);
		if (index < 0) return;
		final confirmed = await showDialog<bool>(
			context: context,
			builder: (context) => AlertDialog(
				title: const Text('删除这条记录？'),
				content: Text(
					'${entry.date} · ${entry.activity} · ${entry.minutes} 分钟'
					'${entry.note == null ? '' : '\n${entry.note}'}\n\n'
					'删除后无法恢复；已生成的周总结不受影响，可在面板中重新生成。',
				),
				actions: [
					TextButton(
						onPressed: () => Navigator.pop(context, false),
						child: const Text('取消'),
					),
					FilledButton(
						onPressed: () => Navigator.pop(context, true),
						child: const Text('删除'),
					),
				],
			),
		);
		if (confirmed != true || !mounted) return;
		await widget.onRemove(index);
		if (!mounted) return;
		setState(() => _entries.removeAt(index));
	}

	Future<void> _editDraftNote() async {
		_noteDraftController.text = _draftNote;
		final saved = await showDialog<bool>(
			context: context,
			builder: (context) => AlertDialog(
				title: const Text('文字笔记'),
				content: ConstrainedBox(
					constraints: const BoxConstraints(maxWidth: 560),
					child: TextField(
						controller: _noteDraftController,
						autofocus: true,
						minLines: 8,
						maxLines: 14,
						decoration: const InputDecoration(
							hintText: '记录今天学了什么、卡在哪里、下一步打算……不限字数',
							border: OutlineInputBorder(),
						),
					),
				),
				actions: [
					TextButton(
						onPressed: () => Navigator.pop(context, false),
						child: const Text('取消'),
					),
					FilledButton(
						onPressed: () => Navigator.pop(context, true),
						child: const Text('保存'),
					),
				],
			),
		);
		if (saved != true || !mounted) return;
		setState(() => _draftNote = _noteDraftController.text.trim());
	}

	Future<void> _showEntryDetail(SkillLogEntry entry) async {
		final note = entry.note;
		final muted = Theme.of(context).colorScheme.onSurfaceVariant;
		final primary = Theme.of(context).colorScheme.primary;
		final errorColor = Theme.of(context).colorScheme.error;
		await showDialog<void>(
			context: context,
			builder: (dialogContext) => AlertDialog(
				title: Text('${entry.date} · ${entry.activity} · ${entry.minutes} 分钟'),
				content: ConstrainedBox(
					constraints: const BoxConstraints(maxWidth: 560),
					child: SingleChildScrollView(
						child: Column(
							mainAxisSize: MainAxisSize.min,
							crossAxisAlignment: CrossAxisAlignment.start,
							children: [
								SelectableText(
									note == null || note.isEmpty ? '这条记录没有文字笔记。' : note,
									style: const TextStyle(height: 1.6),
								),
								if (entry.links.isNotEmpty) ...[
									const SizedBox(height: 10),
									Text('相关链接',
											style: TextStyle(fontSize: 12, color: muted)),
									const SizedBox(height: 4),
									for (final link in entry.links)
										Row(children: [
											Icon(Icons.link, size: 14, color: muted),
											const SizedBox(width: 4),
											Expanded(
												child: Text(
													link,
													maxLines: 2,
													overflow: TextOverflow.ellipsis,
													style: TextStyle(fontSize: 12, color: primary),
												),
											),
											IconButton(
												onPressed: () {
													Clipboard.setData(ClipboardData(text: link));
												},
												tooltip: '复制链接',
												iconSize: 14,
												padding: EdgeInsets.zero,
												constraints: const BoxConstraints(
														minWidth: 30, minHeight: 30),
												icon: const Icon(Icons.copy_all_outlined),
											),
										]),
								],
							],
						),
					),
				),
				actions: [
					TextButton.icon(
						onPressed: () {
							Navigator.pop(dialogContext);
							_removeEntry(entry);
						},
						style: TextButton.styleFrom(foregroundColor: errorColor),
						icon: const Icon(Icons.delete_outline, size: 18),
						label: const Text('删除'),
					),
					TextButton(
						onPressed: () => Navigator.pop(dialogContext),
						child: const Text('关闭'),
					),
				],
			),
		);
	}

	Widget _buildArchivedReview(String week) {
		final review = _reviews[week]!;
		final raw = widget.savedReviews[week];
		final generatedAt = raw?['generated_at'];
		final generatedLabel = generatedAt is String && generatedAt.length >= 10
				? ' · 生成于 ${generatedAt.substring(0, 10)}'
				: '';
		final muted = Theme.of(context).colorScheme.onSurfaceVariant;
		final primary = Theme.of(context).colorScheme.primary;
		final isCurrent = week == widget.weekStart;
		return Card(
			margin: const EdgeInsets.only(bottom: 8),
			child: ExpansionTile(
				tilePadding: const EdgeInsets.symmetric(horizontal: 12),
				childrenPadding: const EdgeInsets.fromLTRB(12, 0, 12, 12),
				title: Text(
					'${weekNumberLabel(week)}（${weekRangeLabel(week)}）'
					'${isCurrent ? ' · 本周' : ''}',
					style: const TextStyle(fontSize: 14, fontWeight: FontWeight.w600),
				),
				subtitle: Text(
					'${review.count} 次 · ${review.totalMinutes} 分钟 · '
					'覆盖 ${review.activeDays} 天$generatedLabel',
					style: TextStyle(fontSize: 12, color: muted),
				),
				children: [
					Row(children: [
						Icon(Icons.auto_awesome, size: 14, color: primary),
						const SizedBox(width: 4),
						Expanded(
							child: Text(review.sourceLabel,
									style: TextStyle(fontSize: 12, color: primary)),
						),
						if (review.model != null)
							Text(review.model!,
									style: TextStyle(fontSize: 11, color: muted)),
					]),
					const SizedBox(height: 6),
					Align(
						alignment: Alignment.centerLeft,
						child: SelectableText(review.review,
								style: const TextStyle(height: 1.5)),
					),
					if (!review.fromAi) ...[
						const SizedBox(height: 6),
						Align(
							alignment: Alignment.centerLeft,
							child: Text(
								'在 backend/.env 配置 LLM_API_KEY 后重新生成，'
								'即可切换为大模型版本。',
								style: TextStyle(fontSize: 12, color: muted),
							),
						),
					],
					if (isCurrent && _reviewStale) ...[
						const SizedBox(height: 6),
						Align(
							alignment: Alignment.centerLeft,
							child: Text('该总结生成后记录有变化，建议重新生成。',
									style: TextStyle(fontSize: 12, color: muted)),
						),
					],
				],
			),
		);
	}

	Future<void> _loadReview() async {
		if (_reviewLoading) return;
		setState(() {
			_reviewLoading = true;
			_reviewError = null;
		});
		try {
			final review = await ApiService.fetchProgressReview(
				occupationId: widget.occupationId,
				skillId: widget.node.skillId!,
				currentLevel: widget.currentLevel,
				requiredLevel: widget.requiredLevel,
				weekStart: widget.weekStart,
				entries: _weekEntries,
			);
			await widget.onSaveReview(widget.weekStart, review);
			if (!mounted) return;
			setState(() => _reviews[widget.weekStart] = review);
		} on Exception catch (error) {
			if (!mounted) return;
			setState(() => _reviewError = '$error');
		} finally {
			if (mounted) setState(() => _reviewLoading = false);
		}
	}

	Widget _buildWeekGroup(String weekStart, List<SkillLogEntry> entries,
			Color muted) {
		final minutes = entries.fold<int>(0, (sum, entry) => sum + entry.minutes);
		final isCurrent = weekStart == widget.weekStart;
		final review = _reviews[weekStart];
		return Card(
			margin: const EdgeInsets.only(bottom: 8),
			child: ExpansionTile(
				initiallyExpanded: isCurrent,
				tilePadding: const EdgeInsets.symmetric(horizontal: 12),
				childrenPadding: const EdgeInsets.fromLTRB(12, 0, 12, 10),
				title: Text(
					'${isCurrent ? '本周 · ' : ''}${weekNumberLabel(weekStart)}'
					'（${weekRangeLabel(weekStart)}）',
					style: const TextStyle(fontSize: 14, fontWeight: FontWeight.w600),
				),
				subtitle: Text(
					'${entries.length} 次 · $minutes 分钟'
					'${review == null ? '' : ' · 已归档周总结'}',
					style: TextStyle(fontSize: 12, color: muted),
				),
				children: [
					for (final entry in entries)
						_LogEntryRow(
								entry: entry,
								onOpen: () => _showEntryDetail(entry)),
				],
			),
		);
	}

	@override
	Widget build(BuildContext context) {
		final muted = Theme.of(context).colorScheme.onSurfaceVariant;
		final groups = groupEntriesByWeek(_entries);
		final reviewWeeks = _reviews.keys.toList()..sort((a, b) => b.compareTo(a));
		return Padding(
			padding:
					EdgeInsets.only(bottom: MediaQuery.of(context).viewInsets.bottom),
			child: SafeArea(
				child: Center(
					child: ConstrainedBox(
						constraints: BoxConstraints(
							maxWidth: 820,
							maxHeight: MediaQuery.of(context).size.height * 0.85,
						),
						child: SingleChildScrollView(
							padding: const EdgeInsets.fromLTRB(20, 0, 20, 24),
							child: Column(
								crossAxisAlignment: CrossAxisAlignment.start,
								children: [
									Text('「${widget.node.skillName}」学习进步记录',
											style: const TextStyle(
													fontSize: 18, fontWeight: FontWeight.w700)),
									const SizedBox(height: 4),
									Text(
										'本周（自 ${widget.weekStart}）：${_weekEntries.length} 次 · '
										'$_totalMinutes 分钟 · 覆盖 $_activeDays 天；'
										'自评 ${widget.currentLevel} 级 / 要求 ${widget.requiredLevel} 级。',
										style: TextStyle(color: muted, height: 1.4),
									),
									const Divider(height: 24),
									Text('学习笔记归档（按周）',
											style: const TextStyle(fontWeight: FontWeight.w600)),
									const SizedBox(height: 4),
									Text(
										'记录长期保存在本机，按周归档；点记录行查看笔记全文与链接，'
										'删除也在详情里。',
										style: TextStyle(fontSize: 12, color: muted, height: 1.4),
									),
									const SizedBox(height: 4),
									if (groups.isEmpty)
										Padding(
											padding: const EdgeInsets.symmetric(vertical: 10),
											child: Text('还没有记录，添加第一条后会自动按周归档。',
													style: TextStyle(color: muted)),
										)
									else
										for (final group in groups.entries)
											_buildWeekGroup(
													group.key, group.value, muted),
									const Divider(height: 24),
									Text('添加记录（${formatDate(DateTime.now())}）',
											style: const TextStyle(fontWeight: FontWeight.w600)),
									const SizedBox(height: 8),
									Wrap(
										spacing: 8,
										runSpacing: 6,
										children: [
											for (final minutes in const <int>[15, 30, 45, 60, 90, 120])
												ChoiceChip(
													label: Text('$minutes 分钟'),
													selected: _minutes == minutes,
													onSelected: (_) =>
															setState(() => _minutes = minutes),
												),
										],
									),
									const SizedBox(height: 8),
									Wrap(
										spacing: 8,
										runSpacing: 6,
										children: [
											for (final activity in skillLogActivities)
												ChoiceChip(
													label: Text(activity),
													selected: _activity == activity,
													onSelected: (_) =>
															setState(() => _activity = activity),
												),
										],
									),
									const SizedBox(height: 8),
									InkWell(
										onTap: _saving ? null : _editDraftNote,
										borderRadius: BorderRadius.circular(4),
										child: InputDecorator(
											decoration: const InputDecoration(
												labelText: '文字笔记（弹窗编辑，不限字数）',
												border: OutlineInputBorder(),
												isDense: true,
											),
											child: Text(
												_draftNote.isEmpty
														? '点击写笔记 / 查看已填内容'
														: _draftNote,
												maxLines: 2,
												overflow: TextOverflow.ellipsis,
												style: TextStyle(
													color: _draftNote.isEmpty ? muted : null,
													height: 1.3,
												),
											),
										),
									),
									const SizedBox(height: 4),
									TextField(
										controller: _linksController,
										minLines: 1,
										maxLines: 3,
										decoration: const InputDecoration(
											labelText: '相关链接（选填）',
											hintText: '每行粘贴一个网址，最多 5 个，如 https://example.com/article',
											border: OutlineInputBorder(),
											isDense: true,
										),
									),
									const SizedBox(height: 8),
									FilledButton.icon(
										onPressed: _saving ? null : _addEntry,
										icon: const Icon(Icons.add, size: 18),
										label: const Text('添加记录'),
									),
									const Divider(height: 24),
									Text('本周总结',
											style: const TextStyle(fontWeight: FontWeight.w600)),
									const SizedBox(height: 4),
									Text(
										'生成后自动归档并收起：按「年 + ISO 周序号」编号（周一为一周开始），'
										'点下方周标题即可展开查看。',
										style: TextStyle(fontSize: 12, color: muted, height: 1.4),
									),
									const SizedBox(height: 8),
									FilledButton.tonalIcon(
										onPressed: _reviewLoading ? null : _loadReview,
										icon: const Icon(Icons.auto_awesome, size: 18),
										label: Text(_weekReview == null
												? '生成本周总结与下一步建议'
												: '重新生成本周总结'),
									),
									const SizedBox(height: 10),
									if (_reviewLoading)
										Padding(
											padding: const EdgeInsets.symmetric(vertical: 8),
											child: Row(children: [
												const SizedBox(
													width: 16,
													height: 16,
													child: CircularProgressIndicator(strokeWidth: 2),
												),
												const SizedBox(width: 10),
												Text('正在生成周总结与下一步建议…',
														style: TextStyle(color: muted)),
											]),
										)
									else if (_reviewError != null) ...[
										Text('周总结获取失败：$_reviewError',
												style: TextStyle(
														color: Theme.of(context).colorScheme.error,
														height: 1.4)),
										const SizedBox(height: 6),
										OutlinedButton.icon(
											onPressed: _loadReview,
											icon: const Icon(Icons.refresh, size: 18),
											label: const Text('重试'),
										),
																		],
									const SizedBox(height: 10),
									Text('周总结归档（按周，${_reviews.length} 周）',
											style: const TextStyle(fontWeight: FontWeight.w600)),
									const SizedBox(height: 4),
									Text(
										'自动归档后默认收起，点周标题展开查看该周总结。',
										style: TextStyle(fontSize: 12, color: muted, height: 1.4),
									),
									const SizedBox(height: 6),
									if (reviewWeeks.isEmpty)
										Text('暂无归档，生成本周总结后自动出现在这里。',
												style: TextStyle(fontSize: 12, color: muted))
									else
										for (final week in reviewWeeks)
											_buildArchivedReview(week),
								],
							),
						),
					),
				),
			),
		);
	}
}
