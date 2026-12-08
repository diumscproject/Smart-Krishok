import 'package:material_ui/material_ui.dart';

import '../api/models.dart';
import '../state/app_state.dart';
import '../ui/common.dart';
import 'catalogue_screen.dart';

/// Only AUTHORIZED dealers in the farmer's OWN zone. The restriction is a core project rule,
/// so the screen states it openly instead of silently filtering.
class DealersScreen extends StatelessWidget {
  const DealersScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final app = AppScope.of(context);
    final zone = app.farmer?.zone.name ?? 'your zone';
    return Scaffold(
      appBar: AppBar(title: const Text('Dealers in your zone')),
      body: Column(children: [
        Container(
          key: const Key('zoneBanner'),
          width: double.infinity,
          color: const Color(0xFFE8F5E9),
          padding: const EdgeInsets.all(14),
          child: Row(children: [
            const Icon(Icons.lock_outline, color: krishokGreen, size: 30),
            const SizedBox(width: 12),
            Expanded(
              child: Text(
                'Showing only authorized dealers in your zone: $zone.\n'
                'Subsidy rules do not allow buying outside your zone.',
                style: const TextStyle(fontSize: 16),
              ),
            ),
          ]),
        ),
        Expanded(
          child: Loader<List<Dealer>>(
            load: app.api.dealers,
            empty: 'No authorized dealer is active in $zone right now.',
            builder: (context, dealers, _) => ListView.builder(
              padding: const EdgeInsets.all(12),
              itemCount: dealers.length,
              itemBuilder: (context, i) {
                final d = dealers[i];
                return Card(
                  child: ListTile(
                    contentPadding: const EdgeInsets.all(12),
                    leading: const Icon(Icons.storefront, size: 40, color: krishokGreen),
                    title: Text(d.shopName, style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w600)),
                    subtitle: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                      Text('${d.name} · ${d.phone}', style: const TextStyle(fontSize: 15)),
                      if (d.address != null) Text(d.address!, style: const TextStyle(fontSize: 15)),
                      const SizedBox(height: 4),
                      Wrap(spacing: 8, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
                        StatusChip(d.authorizationStatus),
                        Text('Zone ${d.zone.name}', style: const TextStyle(fontSize: 14)),
                      ]),
                    ]),
                    trailing: const Icon(Icons.chevron_right),
                    onTap: () => Navigator.of(context).push(MaterialPageRoute(
                        builder: (_) => CatalogueScreen(dealerId: d.id, shopName: d.shopName))),
                  ),
                );
              },
            ),
          ),
        ),
      ]),
    );
  }
}
