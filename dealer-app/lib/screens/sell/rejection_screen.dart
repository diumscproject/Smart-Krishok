import 'package:material_ui/material_ui.dart';

import '../../api/api_client.dart';
import '../../ui/common.dart';

/// A sale the rule engine refused. The order is closed as REJECTED on the
/// server; the dealer starts again if the problem can be fixed.
class RejectionScreen extends StatelessWidget {
  const RejectionScreen({super.key, required this.error, required this.title});

  final ApiException error;
  final String title;

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: Text(title), backgroundColor: kRed),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          RejectionView(error: error),
          if (error.code == 'OUT_OF_STOCK') ...[
            const SizedBox(height: 8),
            const Text(
              'A restock alert has been sent to you. No money was taken from the farmer.',
              style: TextStyle(fontSize: 16, fontWeight: FontWeight.w600),
            ),
          ],
          const SizedBox(height: 24),
          FilledButton(
            key: const Key('rejection-done'),
            onPressed: () => Navigator.of(context).pop(),
            child: const Text('Done'),
          ),
        ],
      ),
    );
  }
}
