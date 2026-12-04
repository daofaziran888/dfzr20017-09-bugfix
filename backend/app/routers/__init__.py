"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。"""
from app.routers import resource, business, project_flow

# project_flow 提供 /api/project-flow/** 固定前缀，必须先于 resource 的
# /api/{module}/{entry_id} 动态路由注册，避免被整数路径参数抢先匹配。
ROUTERS = [business, project_flow, resource]
