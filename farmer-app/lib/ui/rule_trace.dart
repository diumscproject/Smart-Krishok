import 'package:material_ui/material_ui.dart';

import '../api/api_client.dart';
import 'common.dart';

/// Explains a rejection: the backend's reason in large text, then the rule-engine trace
/// (every check with PASS / FAIL / SKIPPED). Rejections are the heart of the project, so the
/// farmer (and the audience) sees exactly which rule stopped the purchase.
class RejectionView extends StatelessWidget {
  const RejectionView({super.key, required this.error, this.title = 'Purchase not allowed'});
  final ApiException error;
  final String title;

  static String checkLabel(String name) => switch (name) {
        'FARMER_ELIGIBLE' => 'Farmer eligible and active',
        'DEALER_AUTHORIZED' => 'Dealer authorized',
        'DEALER_IN_FARMER_ZONE' => 'Dealer in your zone',
        'PRODUCTS_APPROVED' => 'Products approved under scheme',
        'WITHIN_SEASON_LIMIT' => 'Within season limit',
        'DEALER_HAS_STOCK' => 'Dealer has stock',
        'BALANCE_SUFFICIENT' => 'Card balance sufficient',
        'OTP_VALID' => 'One-time code valid',
        _ => name.replaceAll('_', ' '),
      };

  @override
  Widget build(BuildContext context) {
    final checks = error.checks;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      const Icon(Icons.block, color: rejectRed, size: 72),
      const SizedBox(height: 8),
      Text(title, textAlign: TextAlign.center,
          style: const TextStyle(fontSize: 26, fontWeight: FontWeight.bold, color: rejectRed)),
      const SizedBox(height: 12),
      Text(error.message, key: const Key('rejectionMessage'), textAlign: TextAlign.center,
          style: const TextStyle(fontSize: 20)),
      const SizedBox(height: 6),
      Text(
        [
          'Reason code: ${error.code}',
          if (error.failedCheck != null) 'Rule ${error.failedCheck} of 8',
        ].join(' · '),
        textAlign: TextAlign.center,
        style: const TextStyle(fontSize: 15, color: Colors.black54),
      ),
      const SizedBox(height: 6),
      const Text('This rejection is recorded and you will get an SMS.',
          textAlign: TextAlign.center, style: TextStyle(fontSize: 15, color: Colors.black54)),
      if (checks.isNotEmpty) ...[
        const SizedBox(height: 16),
        const Text('Rule checks', style: TextStyle(fontSize: 18, fontWeight: FontWeight.w600)),
        Card(
          child: Column(children: [
            for (final c in checks)
              ListTile(
                dense: true,
                leading: Icon(
                  switch ('${c['result']}') {
                    'PASS' => Icons.check_circle,
                    'FAIL' => Icons.cancel,
                    _ => Icons.remove_circle_outline,
                  },
                  color: switch ('${c['result']}') {
                    'PASS' => krishokGreen,
                    'FAIL' => rejectRed,
                    _ => Colors.grey,
                  },
                ),
                title: Text('${c['check']}. ${checkLabel('${c['name']}')}', style: const TextStyle(fontSize: 16)),
                subtitle: c['result'] == 'FAIL' && c['detail'] != null ? Text('${c['detail']}') : null,
                trailing: Text('${c['result']}', style: const TextStyle(fontWeight: FontWeight.w600)),
              ),
          ]),
        ),
      ],
    ]);
  }
}
