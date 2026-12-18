
import pandas as pd

def concat():
   for t in ["","atwork_sub"]:
      pd.concat([pd.read_parquet(f"C:/Users/will.alexander/wkspc/SimOR/resident/outputs/{mpo}/estimation_data_bundle/{t}tour_mode_choice/{t}tour_mode_choice_values_combined.parquet")
                  for mpo in ['metro','skats','lcog']]
                  ).drop(
                     columns="phone_contact"
         ).to_parquet(f"D:/projects/clients/Oregon_HTS/tasks/estimation/output/estimation_data_bundle/{t}tour_mode_choice/{t}tour_mode_choice_values_combined.parquet")

def clean():
   walk_transit = ['util_WALK_TRANSIT_In_vehicle_time', 'util_WALK_TRANSIT_iwait_time', 'util_WALK_TRANSIT_transfer_wait_time', 
         'util_WALK_TRANSIT_transfer_WALK_TRANSIT_time', 'util_WALK_TRANSIT_walk_time', 'util_WALK_TRANSIT_stop_type_constant', 
         'util_WALK_TRANSIT_vehicle_type_constant','walk_transit_walk_time_out', 'walk_transit_walk_time_inb',]
   pnr_transit = [ 'util_PNR_TRANSIT_Walk_time_at_attraction_end', 'pnr_transit_walk_time_out', 
                 'pnr_transit_walk_time_inb',]
   knr_transit = ['util_KNR_TRANSIT_In_vehicle_time', 'util_KNR_TRANSIT_iwait_time', 'util_KNR_TRANSIT_transfer_wait_time', 
                  'util_KNR_TRANSIT_walk_time_at_attraction_end', 'util_KNR_TRANSIT_drive_time_at_access_end', 
                  'util_KNR_TRANSIT_Walk_other_time', 'util_KNR_TRANSIT_stop_type_constant', 'util_KNR_TRANSIT_vehicle_type_constant',
                  'knr_transit_walk_time_out', 'knr_transit_walk_time_inb', 'knr_total_tiv', 'knr_total_fwt', 'knr_total_xwt', 
                  'knr_drive_time', 'knr_drive_dist', 'knr_other_walk_time', 'knr_veh_constant', 'knr_stop_constant', 'ktw_odt_xfr', 'wtk_odt_xfr', ]
   bike_transit = ['util_BIKE_TRANSIT_In_vehicle_time', 'util_BIKE_TRANSIT_iwait_time', 
         'util_BIKE_TRANSIT_transfer_wait_time', 'util_BIKE_TRANSIT_Walk_time_at_attraction_end', 'util_BIKE_TRANSIT_bike_time_at_production_end',
         'util_BIKE_TRANSIT_Walk_other_time', 'util_BIKE_TRANSIT_stop_type_constant', 'util_BIKE_TRANSIT_vehicle_type_constant',  
         'knr_transit_walk_time_out', 'knr_transit_walk_time_inb', 'knr_total_tiv', 'knr_total_fwt', 'knr_total_xwt', 
         'knr_drive_dist', 'knr_other_walk_time', 'knr_veh_constant', 'knr_stop_constant', 'ktw_odt_xfr', 'wtk_odt_xfr',  ]
   ebike = [ 'util_ebike_ivt', 'util_ebike_access', 'ebike_access_out', 'ebike_access_inb']
   escooter = [ 'util_escooter_ivt', 'util_escooter_access', 'ESCOOACCTIME', 'escooter_access_out', 'escooter_access_inb',]

   for t in ["","atwork_sub"]:
      df = pd.read_parquet(f"D:/projects/clients/Oregon_HTS/tasks/estimation/output/estimation_data_bundle/{t}tour_mode_choice/{t}tour_mode_choice_values_combined.parquet")

      invalid_rows = (
         ((df[escooter].abs() >= 999).any(axis=1) & (df.override_choice == 'ESCOOTER')) |
         ((df[pnr_transit].abs() >= 999).any(axis=1) & (df.override_choice == 'PNR_TRANSIT')) |
         ((df[knr_transit].abs() >= 999).any(axis=1) & (df.override_choice == 'KNR_TRANSIT')) |
         ((df[bike_transit].abs() >= 999).any(axis=1) & (df.override_choice == 'BIKE_TRANSIT')) |
         ((df[ebike].abs() >= 999).any(axis=1) & (df.override_choice == 'EBIKE'))
      )
      df = df[~invalid_rows]
      print(f"Removed {invalid_rows.sum()} invalid rows for {t}tour_mode_choice")

      for col in set(walk_transit) | set(pnr_transit) | set(knr_transit) | set(bike_transit) | set(ebike) | set(escooter):
         df[col] = df[col].mask(df[col].abs() >= 999, other=0)
      df.override_choice = df.override_choice.replace({'SOV':'DRIVEALONE','HOV2':'SHARED2','HOV3':'SHARED3'})
      df.to_parquet(f"D:/projects/clients/Oregon_HTS/tasks/estimation/output/estimation_data_bundle/{t}tour_mode_choice/{t}tour_mode_choice_values_combined.parquet")