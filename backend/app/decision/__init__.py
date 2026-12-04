"""Phase 7 decision layer: risk + TTC -> fuzzy controller -> action evaluator -> navigation.

Reuses the simulation's lidar, constant-velocity predictor, planners and SafetyGuard.
The SafetyGuard keeps final authority over every command.
"""
