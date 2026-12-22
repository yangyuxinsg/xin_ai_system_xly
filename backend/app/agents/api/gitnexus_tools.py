import asyncio

from langchain_mcp_adapters.client import MultiServerMCPClient

client = MultiServerMCPClient(
    {
        'gitnexus': {
            # stdio本地
            'transport': 'stdio',
            'command': 'npx.cmd',
            'args': ['-y', 'gitnexus@1.6.12', 'mcp']
        #     实际命令：npx.cmd -y gitnexus@1.6.12 mcp
        }
    }
)

gitnexus_tools=asyncio.run(client.get_tools())


# for tool in gitnexus_tools:
#     print(tool.name)
