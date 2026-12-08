import 'package:material_ui/material_ui.dart';

import '../api/api_client.dart';
import '../api/models.dart';

const kGreen = Color(0xFF1B7F3B);
const kRed = Color(0xFFC62828);
const kAmber = Color(0xFFB26A00);

/// Plain, high-contrast theme that stays legible on a projector.
ThemeData buildTheme() {
  final scheme = ColorScheme.fromSeed(seedColor: kGreen, brightness: Brightness.light);
  final base = ThemeData(colorScheme: scheme, useMaterial3: true);
  return base.copyWith(
    textTheme: base.textTheme.apply(fontSizeFactor: 1.08),
    appBarTheme: AppBarTheme(
      backgroundColor: kGreen,
      foregroundColor: Colors.white,
      titleTextStyle: base.textTheme.titleLarge?.copyWith(color: Colors.white, fontWeight: FontWeight.w600),
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        minimumSize: const Size(64, 56),
        textStyle: const TextStyle(fontSize: 18, fontWeight: FontWeight.w600),
      ),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(minimumSize: const Size(64, 52), textStyle: const TextStyle(fontSize: 16)),
    ),
    inputDecorationTheme: const InputDecorationTheme(border: OutlineInputBorder()),
  );
}

/// Turns any error into a sentence for the dealer.
String describeError(Object error) {
  if (error is ApiException) return error.message;
  if (error is NetworkException) return error.message;
  if (error is String) return error;
  return 'Something went wrong: $error';
}

/// Error box with an optional retry. Shows the backend's own message.
class ErrorPanel extends StatelessWidget {
  const ErrorPanel({super.key, required this.error, this.onRetry});

  final Object error;
  final VoidCallback? onRetry;

  @override
  Widget build(BuildContext context) {
    final offline = error is NetworkException;
    final code = error is ApiException ? (error as ApiException).code : null;
    return Card(
      color: offline ? const Color(0xFFFFF3E0) : const Color(0xFFFFEBEE),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(children: [
              Icon(offline ? Icons.wifi_off : Icons.error_outline, color: offline ? kAmber : kRed),
              const SizedBox(width: 8),
              Expanded(
                child: Text(offline ? 'No connection' : (error is ApiException ? 'Refused by the server' : 'Check this'),
                    style: Theme.of(context).textTheme.titleMedium?.copyWith(fontWeight: FontWeight.bold)),
              ),
            ]),
            const SizedBox(height: 8),
            Text(describeError(error), key: const Key('error-message'), style: const TextStyle(fontSize: 17)),
            if (code != null) ...[
              const SizedBox(height: 4),
              Text('Code: $code', style: const TextStyle(color: Colors.black54)),
            ],
            if (onRetry != null) ...[
              const SizedBox(height: 12),
              OutlinedButton.icon(onPressed: onRetry, icon: const Icon(Icons.refresh), label: const Text('Try again')),
            ],
          ],
        ),
      ),
    );
  }
}

/// A rule-engine rejection: the reason in large type, then the check trace
/// (which of the 8 checks passed, which one failed, which were skipped).
class RejectionView extends StatelessWidget {
  const RejectionView({super.key, required this.error});

  final ApiException error;

  @override
  Widget build(BuildContext context) {
    final checks = error.checks;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Card(
          color: const Color(0xFFFFEBEE),
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              const Row(children: [
                Icon(Icons.block, color: kRed, size: 32),
                SizedBox(width: 8),
                Text('REJECTED', style: TextStyle(color: kRed, fontSize: 24, fontWeight: FontWeight.bold)),
              ]),
              const SizedBox(height: 12),
              Text(error.message,
                  key: const Key('rejection-message'), style: const TextStyle(fontSize: 19, height: 1.3)),
              const SizedBox(height: 8),
              Text(
                [
                  'Code: ${error.code}',
                  if (error.check != null) 'Check ${error.check}: ${error.checkName ?? ''}',
                ].join('   ·   '),
                style: const TextStyle(color: Colors.black54),
              ),
            ]),
          ),
        ),
        if (checks.isNotEmpty) ...[
          const SizedBox(height: 12),
          Text('Rule checks', style: Theme.of(context).textTheme.titleMedium),
          const SizedBox(height: 4),
          for (final c in checks) RuleCheckTile(check: c),
        ],
        const SizedBox(height: 12),
        const Text('This rejection is recorded in the audit log and the farmer has been sent an SMS.',
            style: TextStyle(color: Colors.black54)),
      ],
    );
  }
}

class RuleCheckTile extends StatelessWidget {
  const RuleCheckTile({super.key, required this.check});

  final RuleCheck check;

  @override
  Widget build(BuildContext context) {
    final (icon, color) = switch (check.result) {
      'PASS' => (Icons.check_circle, kGreen),
      'FAIL' => (Icons.cancel, kRed),
      _ => (Icons.remove_circle_outline, Colors.grey),
    };
    return ListTile(
      dense: true,
      leading: Icon(icon, color: color),
      title: Text('${check.check}. ${check.name.replaceAll('_', ' ')}',
          style: TextStyle(fontWeight: check.result == 'FAIL' ? FontWeight.bold : FontWeight.normal)),
      subtitle: check.message == null ? null : Text(check.message!),
      trailing: Text(check.result, style: TextStyle(color: color, fontWeight: FontWeight.w600)),
    );
  }
}

/// Coloured label for an order status.
class StatusChip extends StatelessWidget {
  const StatusChip(this.status, {super.key});

  final String status;

  @override
  Widget build(BuildContext context) {
    final color = switch (status) {
      'PAID' || 'COMPLETED' => kGreen,
      'FULFILLED' => Colors.blueGrey,
      'REJECTED' || 'FAILED' || 'CANCELLED' => kRed,
      _ => kAmber,
    };
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
      decoration: BoxDecoration(
        color: color.withValues(alpha: 0.12),
        borderRadius: BorderRadius.circular(6),
        border: Border.all(color: color),
      ),
      child: Text(status.replaceAll('_', ' '),
          style: TextStyle(color: color, fontWeight: FontWeight.w600, fontSize: 13)),
    );
  }
}

String formatTime(DateTime? t) {
  if (t == null) return '';
  final l = t.toLocal();
  String two(int v) => v.toString().padLeft(2, '0');
  return '${l.year}-${two(l.month)}-${two(l.day)} ${two(l.hour)}:${two(l.minute)}';
}

/// Loads data once, shows a spinner while waiting and an error with retry.
class AsyncView<T> extends StatefulWidget {
  const AsyncView({super.key, required this.load, required this.builder});

  final Future<T> Function() load;
  final Widget Function(BuildContext context, T data, Future<void> Function() reload) builder;

  @override
  State<AsyncView<T>> createState() => _AsyncViewState<T>();
}

class _AsyncViewState<T> extends State<AsyncView<T>> {
  T? _data;
  Object? _error;
  bool _loading = true;

  @override
  void initState() {
    super.initState();
    _reload();
  }

  Future<void> _reload() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final d = await widget.load();
      if (!mounted) return;
      setState(() {
        _data = d;
        _loading = false;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _error = e;
        _loading = false;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    if (_loading && _data == null) {
      return const Center(child: Padding(padding: EdgeInsets.all(32), child: CircularProgressIndicator()));
    }
    if (_error != null && _data == null) {
      return ListView(padding: const EdgeInsets.all(16), children: [ErrorPanel(error: _error!, onRetry: _reload)]);
    }
    return Column(children: [
      if (_loading) const LinearProgressIndicator(),
      if (_error != null) Padding(padding: const EdgeInsets.all(8), child: ErrorPanel(error: _error!, onRetry: _reload)),
      Expanded(child: widget.builder(context, _data as T, _reload)),
    ]);
  }
}

void showSnack(BuildContext context, String text, {bool error = false}) {
  ScaffoldMessenger.of(context)
    ..hideCurrentSnackBar()
    ..showSnackBar(SnackBar(content: Text(text), backgroundColor: error ? kRed : null));
}
